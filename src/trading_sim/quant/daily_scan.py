"""Single-ticker daily scan that combines indicators, regime and the best active strategy."""

from __future__ import annotations

import json
import numpy as np
import pandas as pd

from trading_sim.quant.indicators import compute_half_kelly_pct, compute_volume_profile, run_monte_carlo_and_var
from trading_sim.quant.market_context import compute_quant_score_and_regime, compute_sniper_and_tp_levels, fetch_fundamentals_and_sentiment, get_macro_vix_regime
from trading_sim.quant.ml_meta import compute_ml_meta_and_walk_forward
from trading_sim.quant.modes import compute_xai_feature_importance


def compute_daily_scan(
    ticker: str,
    close: pd.Series,
    volume: pd.Series,
    ind: dict[str, pd.Series],
    signals: dict[str, pd.Series],
    atr_stop_series: pd.Series,
    best_strat: str,
    best_res: dict,
    tuned_params: dict,
    capital: float = 100000.0,
    risk_pct: float = 0.02,
    atr_mult: float = 3.2,
    target_vol: float = 0.25,
) -> dict:
    """คำนวณสัญญาณซื้อขายวันนี้ คะแนน Quant Score (0-100) Volume Profile POC, Monte Carlo VaR, Half-Kelly และขนาดไม้จริง"""
    last_close = float(close.iloc[-1])
    last_atr = float(ind["atr14"].iloc[-1])
    last_vol = float(ind["roll_vol20"].iloc[-1])
    last_rsi = float(ind["rsi14"].iloc[-1])
    last_vwap20 = float(ind["vwap20"].iloc[-1])

    q_meta = compute_quant_score_and_regime(close, ind, best_res)
    vp_meta = compute_volume_profile(close, volume)
    mc_meta = run_monte_carlo_and_var(close, signals[best_strat], shift_signal=(best_strat != "buy_hold"))
    half_kelly_pct = compute_half_kelly_pct(best_res["win_rate_pct"], best_res["payoff_ratio"])


    ml_meta = compute_ml_meta_and_walk_forward(close, ind, signals[best_strat])
    xai_meta = compute_xai_feature_importance(close, ind)
    fund_meta = fetch_fundamentals_and_sentiment(ticker)
    macro_meta = get_macro_vix_regime()

    best_sig_series = signals[best_strat]
    curr_w = float(best_sig_series.iloc[-1])
    prev_w = float(best_sig_series.iloc[-2]) if len(best_sig_series) > 1 else 0.0

    raw_stop = float(atr_stop_series.iloc[-1])
    if np.isnan(raw_stop) or raw_stop <= 0 or raw_stop >= last_close:
        stop_price = max(0.01, last_close - atr_mult * last_atr)
    else:
        stop_price = raw_stop

    stop_dist = max(last_close - stop_price, last_close * 0.01)
    stop_dist_pct = (stop_dist / last_close) * 100.0

    # 1) Risk-Per-Trade Sizing
    risk_budget = capital * risk_pct
    risk_based_value = risk_budget / (stop_dist / last_close)
    risk_based_weight = min(1.0, risk_based_value / max(capital, 1.0))

    # 2) Volatility Target Sizing
    vol_based_weight = float(np.clip(target_vol / max(last_vol, 0.05), 0.20, 1.0))

    # 3) Half-Kelly Cap (ถ้ามีสถิติเทรด >= 3 ไม้และ Half-Kelly > 10% นำมาช่วยถ่วงน้ำหนัก)
    kelly_w = (half_kelly_pct / 100.0) if best_res["trades_count"] >= 3 and half_kelly_pct > 10.0 else vol_based_weight
    rec_weight = min(risk_based_weight, vol_based_weight, max(0.15, kelly_w))

    if curr_w > 0 and prev_w == 0:
        action = "BUY (เข้าซื้อใหม่)"
        order_side = "BUY"
        final_weight = rec_weight * curr_w
    elif curr_w > 0 and prev_w > 0:
        if curr_w < prev_w - 0.05:
            action = "HOLD/TRIM (ถือ+ลดไม้)"
        else:
            action = "HOLD (ถือรันเทรนด์)"
        order_side = "BUY"
        final_weight = rec_weight * curr_w
    elif curr_w == 0 and prev_w > 0:
        action = "SELL (ออก/ตัดขาดทุน)"
        order_side = "SELL"
        final_weight = 0.0
    else:
        action = "WAIT (ถือเงินสด)"
        order_side = "NONE"
        final_weight = 0.0

    alloc_pct = final_weight * 100.0
    alloc_amount = capital * final_weight
    shares = alloc_amount / last_close if last_close > 0 else 0.0
    tuned_str = f"{tuned_params['fast_key'].upper()} | ATR {tuned_params['atr_mult']}x | ADX>{tuned_params['adx_thresh']:.0f}"

    scan_out = {
        "date": close.index[-1].strftime("%Y-%m-%d"),
        "ticker": ticker,
        "best_strategy": best_strat,
        "quant_score": q_meta["quant_score"],
        "grade": q_meta["grade"],
        "regime": q_meta["regime"],
        "weekly_trend": q_meta["weekly_trend"],
        "action": action,
        "order_side": order_side,
        "close": last_close,
        "vwap20": last_vwap20,
        "poc_price": vp_meta["poc_price"],
        "vah_price": vp_meta["vah_price"],
        "val_price": vp_meta["val_price"],
        "vp_status": vp_meta["vp_status"],
        "rsi14": last_rsi,
        "adx14": q_meta["adx14"],
        "ann_vol_pct": last_vol * 100.0,
        "atr14": last_atr,
        "stop_price": stop_price,
        "stop_dist_pct": stop_dist_pct,
        "half_kelly_pct": half_kelly_pct,
        "alloc_pct": alloc_pct,
        "alloc_amount": alloc_amount,
        "shares": shares,
        "risk_amount": alloc_amount * (stop_dist_pct / 100.0),
        "var_95_pct": mc_meta["var_95_pct"],
        "cvar_95_pct": mc_meta["cvar_95_pct"],
        "mc_median_ret_pct": mc_meta["mc_median_ret_pct"],
        "mc_p05_ret_pct": mc_meta["mc_p05_ret_pct"],
        "mc_p95_ret_pct": mc_meta["mc_p95_ret_pct"],
        "mc_prob_profit_pct": mc_meta["mc_prob_profit_pct"],
        "mc_risk_of_ruin_pct": mc_meta["mc_risk_of_ruin_pct"],
        "tuned_params_str": tuned_str,
        "trend_score": q_meta["trend_score"],
        "mtf_score": q_meta["mtf_score"],
        "mom_score": q_meta["mom_score"],
        "reg_score": q_meta["reg_score"],
        "risk_score": q_meta["risk_score"],
        "ml_win_prob_pct": ml_meta["ml_win_prob_pct"],
        "ml_oos_accuracy_pct": ml_meta["ml_oos_accuracy_pct"],
        "wfo_pass_pct": ml_meta["wfo_pass_pct"],
        "wfo_windows_str": ml_meta["wfo_windows_str"],
        "xai_features": json.dumps(xai_meta["xai_features"], ensure_ascii=False),
        "xai_impacts": json.dumps(xai_meta["xai_impacts"]),
        "top_bullish_driver": xai_meta["top_bullish_driver"],
        "top_risk_driver": xai_meta["top_risk_driver"],
        "sortino": best_res.get("sortino", 0.0),
        "omega_ratio": best_res.get("omega_ratio", 1.0),
        "alpha_pct": best_res.get("alpha_pct", 0.0),
        "beta": best_res.get("beta", 1.0),
        "cost_drag_pct": best_res.get("cost_drag_pct", 0.0),
        "macro_vix": macro_meta["vix"],
        "macro_vix_label": macro_meta["macro_label"],
        "fundamental_str": fund_meta["fundamental_str"],
        "news_sentiment": fund_meta["news_sentiment"],
        "news_sentiment_label": fund_meta["news_sentiment_label"],
        "top_headline": fund_meta["top_headline"],
        "opt_alloc_pct": alloc_pct,
        "opt_alloc_amount": alloc_amount,
        "opt_shares": shares,
    }
    return compute_sniper_and_tp_levels(scan_out)

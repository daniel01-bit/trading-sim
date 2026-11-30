"""Cross-sectional momentum over a 30-stock liquid universe, with safe-haven rotation."""

from __future__ import annotations

import numpy as np
import pandas as pd

from trading_sim.quant.constants import RISK_FREE_RATE


LIQUID_UNIVERSE_30 = [
    "AAPL", "MSFT", "NVDA", "AVGO", "AMZN", "META", "GOOGL", "TSLA", "AMD", "NFLX",
    "JPM", "V", "MA", "UNH", "LLY", "XOM", "CVX", "COST", "WMT", "HD",
    "PG", "JNJ", "ORCL", "CRM", "ADBE", "QCOM", "TXN", "LIN", "CAT", "GE",
]


SAFE_HAVEN_ASSETS = ["GLD", "SHY"]  # ทองคำ (Gold ETF) และพันธบัตรรัฐบาลสหรัฐฯ ระยะสั้น 1-3 ปี (Treasury ETF)


def _check_go_no_go_gate(sharpe: float, profit_factor: float, max_dd_pct: float) -> dict:
    """
    Go/No-Go Gate มาตรฐานตาม PROJECT_ROADMAP.md:
      - OOS Sharpe Ratio > 1.20
      - OOS Profit Factor > 1.35
      - OOS Max Drawdown < 15.0% (abs(max_dd_pct) < 15.0)
    """
    pass_sharpe = sharpe > 1.20
    pass_pf = profit_factor > 1.35
    pass_dd = abs(max_dd_pct) < 15.0
    passed = pass_sharpe and pass_pf and pass_dd
    failed_reasons = []
    if not pass_sharpe:
        failed_reasons.append(f"Sharpe {sharpe:.2f} <= 1.20")
    if not pass_pf:
        failed_reasons.append(f"PF {profit_factor:.2f} <= 1.35")
    if not pass_dd:
        failed_reasons.append(f"MaxDD {max_dd_pct:.2f}% >= -15.0%")
    return {
        "gate_passed": passed,
        "gate_status": "PASS" if passed else "FAIL",
        "pass_sharpe": pass_sharpe,
        "pass_pf": pass_pf,
        "pass_dd": pass_dd,
        "failed_reasons": failed_reasons,
    }


def scan_cross_sectional_universe(
    close_map: dict[str, pd.Series],
    spy_close: pd.Series,
    top_n: int = 5,
    hold_buffer: int = 15,
    safe_haven_map: dict[str, pd.Series] | None = None,
) -> dict:
    """
    คัดกรองหุ้นนำตลาดแบบ Cross-Sectional + Dual-Momentum Safe-Haven Rotation (GLD / SHY):
      1) Market Regime Filter: SPY Close > SPY SMA200
         - ถ้า Bullish -> จัดสรรเงินให้ Top N หุ้นนำตลาด (Inverse-Volatility)
         - ถ้า Bearish (SPY <= SMA200) -> หมุนเงินไปพักในสินทรัพย์หลบภัย (GLD เมื่อทองขาขึ้น + SHY พันธบัตรสั้น) แทนถือเงินสด 0%
      2) Risk-Adjusted Momentum Score = (0.60 * Ret_126D + 0.40 * Ret_63D) / max(Vol_20D, 0.12)
    """
    spy_clean = spy_close.dropna()
    spy_sma200 = spy_clean.rolling(200, min_periods=50).mean()
    spy_last = float(spy_clean.iloc[-1])
    spy_ma_last = float(spy_sma200.iloc[-1])
    market_bull = spy_last > spy_ma_last
    spy_ret_126 = float(spy_clean.iloc[-1] / spy_clean.iloc[max(0, len(spy_clean) - 127)] - 1.0)

    ranked = []
    for ticker, ser in close_map.items():
        c = ser.dropna()
        if len(c) < 70:
            continue
        last_p = float(c.iloc[-1])
        sma50 = float(c.rolling(50, min_periods=20).mean().iloc[-1])
        ret_63 = float(c.iloc[-1] / c.iloc[max(0, len(c) - 64)] - 1.0)
        ret_126 = float(c.iloc[-1] / c.iloc[max(0, len(c) - 127)] - 1.0)
        vol_20 = float(c.pct_change().rolling(20, min_periods=10).std().iloc[-1] * np.sqrt(252.0))
        if np.isnan(vol_20) or vol_20 < 0.08:
            vol_20 = 0.12

        blend_ret = 0.60 * ret_126 + 0.40 * ret_63
        risk_adj_mom = blend_ret / max(vol_20, 0.12)
        rs_vs_spy_pct = (ret_126 - spy_ret_126) * 100.0
        above_sma50 = last_p > sma50

        ranked.append({
            "ticker": ticker,
            "close": last_p,
            "sma50": sma50,
            "above_sma50": above_sma50,
            "ret_63_pct": ret_63 * 100.0,
            "ret_126_pct": ret_126 * 100.0,
            "vol_20_pct": vol_20 * 100.0,
            "rs_vs_spy_pct": rs_vs_spy_pct,
            "risk_adj_mom": risk_adj_mom,
            "target_weight_pct": 0.0,
            "status": "ROTATE_OUT",
        })

    ranked.sort(key=lambda r: r["risk_adj_mom"], reverse=True)

    # จัดอันดับและคำนวณน้ำหนัก Inverse-Volatility ให้เฉพาะ Top N ที่ผ่านเกณฑ์ทั้งหมด
    eligible = []
    for idx, r in enumerate(ranked, start=1):
        r["rank"] = idx
        if not market_bull:
            r["status"] = "CASH_REGIME (SPY<SMA200)"
        elif idx <= top_n and r["above_sma50"] and r["risk_adj_mom"] > 0.0:
            r["status"] = "ALLOCATE (TOP LEADER)"
            eligible.append(r)
        elif idx <= hold_buffer and r["above_sma50"] and r["risk_adj_mom"] > 0.0:
            r["status"] = "HOLD_BUFFER"
        else:
            r["status"] = "ROTATE_OUT"

    if market_bull and eligible:
        inv_vols = [1.0 / max(r["vol_20_pct"] / 100.0, 0.12) for r in eligible]
        total_iv = sum(inv_vols)
        for r, iv in zip(eligible, inv_vols):
            r["target_weight_pct"] = float(np.clip((iv / total_iv) * 100.0, 0.0, 35.0))
        # Normalize ถ้าน้ำหนักรวมเกิน 100%
        w_sum = sum(r["target_weight_pct"] for r in eligible)
        if w_sum > 100.0:
            for r in eligible:
                r["target_weight_pct"] = r["target_weight_pct"] / w_sum * 100.0

    # จัดสรรเงินที่เหลือ (หรือ 100% ช่วง Bearish) เข้า Dual-Momentum Safe-Haven Rotation (GLD / SHY)
    equity_alloc_sum = sum(r["target_weight_pct"] for r in ranked)
    defensive_budget = max(0.0, 100.0 - equity_alloc_sum)
    safe_haven_alloc: dict[str, float] = {}
    if defensive_budget > 0.5 and safe_haven_map:
        gld_ser = safe_haven_map.get("GLD")
        shy_ser = safe_haven_map.get("SHY")
        gld_bull = False
        if gld_ser is not None and len(gld_ser.dropna()) >= 65:
            gc = gld_ser.dropna()
            g_sma50 = float(gc.rolling(50, min_periods=20).mean().iloc[-1])
            g_ret63 = float(gc.iloc[-1] / gc.iloc[-64] - 1.0)
            gld_bull = (float(gc.iloc[-1]) > g_sma50) and (g_ret63 > 0.0)

        if gld_bull and shy_ser is not None:
            safe_haven_alloc["GLD"] = round(defensive_budget * 0.50, 2)
            safe_haven_alloc["SHY"] = round(defensive_budget * 0.50, 2)
        elif gld_bull:
            safe_haven_alloc["GLD"] = round(defensive_budget * 0.50, 2)
        elif shy_ser is not None:
            safe_haven_alloc["SHY"] = round(defensive_budget, 2)

    sh_sum = sum(safe_haven_alloc.values())
    sh_label = (
        " + ".join(f"{k} {v:.0f}%" for k, v in safe_haven_alloc.items())
        if safe_haven_alloc
        else "CASH 100%"
    )
    regime_lbl = (
        f"BULLISH (SPY {spy_last:,.2f} > SMA200 {spy_ma_last:,.2f})"
        if market_bull
        else f"BEARISH_DEFENSIVE (SPY {spy_last:,.2f} <= SMA200 {spy_ma_last:,.2f} -> {sh_label})"
    )

    return {
        "market_bull": market_bull,
        "spy_close": spy_last,
        "spy_sma200": spy_ma_last,
        "spy_regime_label": regime_lbl,
        "universe_count": len(ranked),
        "allocated_count": len(eligible),
        "safe_haven_alloc": safe_haven_alloc,
        "cash_weight_pct": max(0.0, 100.0 - equity_alloc_sum - sh_sum),
        "rankings": ranked,
    }


def backtest_cross_sectional_portfolio(
    close_map: dict[str, pd.Series],
    spy_close: pd.Series,
    top_n: int = 5,
    hold_buffer: int = 15,
    rebalance_days: int = 21,
    fee: float = 0.001,
    slip_bps: float = 5.0,
    catastrophic_stop_pct: float = 0.15,
    target_port_vol: float = 0.18,
    safe_haven_map: dict[str, pd.Series] | None = None,
) -> dict:
    """
    ทดสอบพอร์ต Cross-Sectional Momentum + Dual-Momentum Safe-Haven Rotation (GLD/SHY) แบบไร้ Look-ahead Bias:
      - ช่วงตลาดขาขึ้น (SPY > SMA200): ถือหุ้นนำตลาด Top N + ถ่วงน้ำหนัก Inverse-Volatility
      - ช่วงตลาดขาลง (SPY <= SMA200) หรือเงินสดสำรองที่เหลือจาก Vol Cap:
        หมุนไปพักใน GLD (50% เมื่อทองขาขึ้น > SMA50 & Ret63 > 0) และ SHY (พันธบัตรสั้น) แทนการถือเงินสด 0%
      - บังคับ Shift 1 Bar (Zero Look-ahead) และหัก Fee 0.1% + Slippage 5 bps ทุกครั้งที่มีการสลับพอร์ต
    """
    df_prices = pd.DataFrame(close_map).sort_index().ffill().dropna(how="all")
    spy_al = spy_close.reindex(df_prices.index).ffill().bfill()
    if len(df_prices) < 150 or df_prices.shape[1] < 2:
        raise ValueError("ข้อมูลไม่เพียงพอสำหรับ Cross-Sectional Portfolio Backtest (ต้องการ >= 150 วัน และ >= 2 หุ้น)")

    eq_tickers = list(df_prices.columns)
    sh_tickers: list[str] = []
    all_prices = df_prices.copy()
    if safe_haven_map:
        for sh_sym in SAFE_HAVEN_ASSETS:
            if sh_sym in safe_haven_map and sh_sym not in all_prices.columns:
                all_prices[sh_sym] = safe_haven_map[sh_sym].reindex(df_prices.index).ffill().bfill()
                sh_tickers.append(sh_sym)

    all_tickers = list(all_prices.columns)
    rets_df = all_prices.pct_change().fillna(0.0)
    spy_rets = spy_al.pct_change().fillna(0.0)
    spy_sma200 = spy_al.rolling(200, min_periods=50).mean()
    spy_vol20 = (spy_rets.rolling(20, min_periods=10).std() * np.sqrt(252.0)).bfill().fillna(0.16).clip(lower=0.08)

    sma50_df = df_prices.rolling(50, min_periods=20).mean()
    ret63_df = df_prices.pct_change(63)
    ret126_df = df_prices.pct_change(126)
    vol20_df = (df_prices.pct_change().fillna(0.0).rolling(20, min_periods=10).std() * np.sqrt(252.0)).clip(lower=0.12)
    score_df = (0.60 * ret126_df + 0.40 * ret63_df) / vol20_df

    gld_sma50 = all_prices["GLD"].rolling(50, min_periods=20).mean() if "GLD" in all_prices.columns else None
    gld_ret63 = all_prices["GLD"].pct_change(63).fillna(0.0) if "GLD" in all_prices.columns else None

    dates = df_prices.index
    n_days = len(dates)
    weights_df = pd.DataFrame(0.0, index=dates, columns=all_tickers)

    warmup = min(130, max(65, n_days // 4))
    held: set[str] = set()
    peak_prices: dict[str, float] = {}
    cur_eq_weights = pd.Series(0.0, index=eq_tickers)

    for i in range(warmup, n_days):
        spy_p = float(spy_al.iloc[i])
        spy_ma200 = float(spy_sma200.iloc[i])
        spy_ok = spy_p > spy_ma200

        # 1) รอบ Rebalance รายเดือน
        if (i - warmup) % rebalance_days == 0:
            if not spy_ok:
                held = set()
                peak_prices = {}
                cur_eq_weights = pd.Series(0.0, index=eq_tickers)
            else:
                day_scores = score_df.iloc[i].dropna().sort_values(ascending=False)
                day_above50 = df_prices.iloc[i] > sma50_df.iloc[i]
                rank_map = {t: r_idx for r_idx, t in enumerate(day_scores.index, start=1)}

                new_held = [
                    t for t in held
                    if t in rank_map and rank_map[t] <= hold_buffer and bool(day_above50.get(t, False)) and float(day_scores[t]) > 0.0
                ]
                for t in day_scores.index:
                    if len(new_held) >= top_n:
                        break
                    if t not in new_held and bool(day_above50.get(t, False)) and float(day_scores[t]) > 0.0:
                        new_held.append(t)

                held = set(new_held)
                peak_prices = {
                    t: max(peak_prices.get(t, float(df_prices.iloc[i][t])), float(df_prices.iloc[i][t]))
                    for t in held
                }
                cur_eq_weights = pd.Series(0.0, index=eq_tickers)
                if held:
                    inv_v = pd.Series({t: 1.0 / max(float(vol20_df.iloc[i][t]), 0.12) for t in held})
                    w_norm = (inv_v / inv_v.sum()).clip(0.0, 0.35)
                    w_norm = w_norm / max(w_norm.sum(), 1.0)
                    vol_scale = float(np.clip(target_port_vol / float(spy_vol20.iloc[i]), 0.55, 1.0))
                    for t, w_val in w_norm.items():
                        cur_eq_weights[t] = float(w_val * vol_scale)

        # 2) เกราะฉุกเฉินระหว่างเดือน (SPY < SMA200 หรือหุ้นรายตัวร่วงเกิน -15%)
        if not spy_ok:
            held = set()
            peak_prices = {}
            cur_eq_weights = pd.Series(0.0, index=eq_tickers)
        elif held:
            for t in list(held):
                cur_p = float(df_prices.iloc[i][t])
                peak_prices[t] = max(peak_prices.get(t, cur_p), cur_p)
                if cur_p <= peak_prices[t] * (1.0 - catastrophic_stop_pct):
                    held.discard(t)
                    peak_prices.pop(t, None)
                    cur_eq_weights[t] = 0.0

        # 3) หมุนเงินส่วนที่ไม่ได้ถือหุ้นไปพักใน Safe-Haven (GLD / SHY) เพื่อสร้างผลตอบแทนช่วงตลาดขาลง
        row_w = pd.Series(0.0, index=all_tickers)
        for t in eq_tickers:
            row_w[t] = float(cur_eq_weights[t])

        defensive_w = max(0.0, 1.0 - float(cur_eq_weights.sum()))
        if defensive_w > 0.01 and sh_tickers:
            gld_bull = (
                "GLD" in sh_tickers
                and float(all_prices["GLD"].iloc[i]) > float(gld_sma50.iloc[i])
                and float(gld_ret63.iloc[i]) > 0.0
            )
            if gld_bull and "SHY" in sh_tickers:
                row_w["GLD"] = defensive_w * 0.50
                row_w["SHY"] = defensive_w * 0.50
            elif gld_bull:
                row_w["GLD"] = defensive_w * 0.50
            elif "SHY" in sh_tickers:
                row_w["SHY"] = defensive_w

        weights_df.iloc[i] = row_w

    # บังคับ Shift 1 Bar (Zero Look-ahead Bias) และ Clip [0.0, 1.0]
    eff_weights = weights_df.shift(1).fillna(0.0).clip(0.0, 1.0)
    row_sums = eff_weights.sum(axis=1)
    over_mask = row_sums > 1.0
    if over_mask.any():
        eff_weights.loc[over_mask] = eff_weights.loc[over_mask].div(row_sums[over_mask], axis=0)

    turnover = eff_weights.diff().abs().fillna(0.0).sum(axis=1)
    unit_cost = fee + (slip_bps / 10000.0)

    eval_slice = slice(warmup, n_days)
    gross_rets = (eff_weights.iloc[eval_slice] * rets_df.iloc[eval_slice]).sum(axis=1)
    net_rets = gross_rets - (turnover.iloc[eval_slice] * unit_cost)
    spy_eval_rets = spy_rets.iloc[eval_slice]

    gross_eq = (1.0 + gross_rets).cumprod() * 100.0
    net_eq = (1.0 + net_rets).cumprod() * 100.0
    spy_eq = (1.0 + spy_eval_rets).cumprod() * 100.0

    gross_ret_pct = float((gross_eq.iloc[-1] / 100.0 - 1.0) * 100.0)
    total_ret_pct = float((net_eq.iloc[-1] / 100.0 - 1.0) * 100.0)
    spy_ret_pct = float((spy_eq.iloc[-1] / 100.0 - 1.0) * 100.0)
    cost_drag_pct = float(max(0.0, gross_ret_pct - total_ret_pct))

    n_eval = max(len(net_rets), 1)
    cagr_pct = float(((net_eq.iloc[-1] / 100.0) ** (252.0 / n_eval) - 1.0) * 100.0) if net_eq.iloc[-1] > 0 else -100.0
    ann_ret = float(net_rets.mean() * 252.0)
    ann_vol = float(net_rets.std() * np.sqrt(252.0))
    sharpe = float((ann_ret - RISK_FREE_RATE) / ann_vol) if ann_vol > 1e-9 else 0.0

    down = net_rets[net_rets < 0]
    down_vol = float(down.std() * np.sqrt(252.0)) if len(down) > 1 else 0.0
    sortino = float((ann_ret - RISK_FREE_RATE) / down_vol) if down_vol > 1e-9 else 0.0

    dd = (net_eq - net_eq.cummax()) / net_eq.cummax() * 100.0
    max_dd_pct = float(dd.min())

    # คำนวณ Profit Factor จากผลตอบแทนรายรอบ Rebalance (ทุก rebalance_days)
    period_rets = net_rets.groupby(np.arange(len(net_rets)) // rebalance_days).apply(lambda r: (1.0 + r).prod() - 1.0)
    wins = period_rets[period_rets > 0]
    losses = period_rets[period_rets < 0]
    pf = float(wins.sum() / abs(losses.sum())) if len(losses) > 0 and abs(losses.sum()) > 1e-9 else (99.99 if wins.sum() > 0 else 0.0)
    win_rate_pct = float((len(wins) / max(len(period_rets), 1)) * 100.0)

    gate = _check_go_no_go_gate(sharpe, pf, max_dd_pct)
    return {
        "start_date": dates[warmup].strftime("%Y-%m-%d"),
        "end_date": dates[-1].strftime("%Y-%m-%d"),
        "eval_days": n_eval,
        "total_ret_pct": total_ret_pct,
        "spy_ret_pct": spy_ret_pct,
        "excess_ret_pct": total_ret_pct - spy_ret_pct,
        "cagr_pct": cagr_pct,
        "max_dd_pct": max_dd_pct,
        "sharpe": sharpe,
        "sortino": sortino,
        "profit_factor": pf,
        "period_win_rate_pct": win_rate_pct,
        "cost_drag_pct": cost_drag_pct,
        "avg_exposure_pct": float(eff_weights.iloc[eval_slice].sum(axis=1).mean() * 100.0),
        "equity": net_eq,
        "spy_equity": spy_eq,
        **gate,
    }

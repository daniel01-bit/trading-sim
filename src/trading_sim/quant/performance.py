"""Strategy evaluation: trade log, risk/return metrics, slippage, benchmark alpha/beta."""

from __future__ import annotations

import numpy as np
import pandas as pd

from trading_sim.quant.constants import RISK_FREE_RATE


def compute_dynamic_slippage_series(
    close: pd.Series,
    ind: dict[str, pd.Series],
    base_slippage_bps: float = 4.0,
) -> pd.Series:
    """
    คำนวณ Dynamic Slippage รายวันตามความผันผวน (ATR% / Rolling Volatility) และสภาพคล่อง (Volume Ratio):
      - Base Slippage = 4 bps (0.04%)
      - Volatility Penalty: เพิ่มตามสัดส่วน ATR(14)/Close
      - Liquidity Adjustment: ถ้าวอลุ่มบางกว่าค่าเฉลี่ย (vol_ratio < 0.8) Slippage จะสูงขึ้น
    คืนค่าเป็นสัดส่วนทศนิยม (เช่น 0.0006 = 0.06% ต่อธุรกรรม)
    """
    base_slip = base_slippage_bps / 10000.0
    c_safe = close.replace(0, np.nan).bfill()
    atr_pct = (ind["atr14"] / c_safe).fillna(0.02).clip(0.005, 0.10)
    vol_ratio = ind["vol_ratio"].fillna(1.0).clip(0.3, 3.0)

    # เมื่อ ATR สูง หรือ Volume บาง (vol_ratio ต่ำ) ต้นทุน Slippage จะเพิ่มขึ้นตามจริง
    vol_mult = (atr_pct / 0.02).clip(0.5, 3.0)
    liq_mult = (1.0 / np.sqrt(vol_ratio)).clip(0.7, 1.8)
    dyn_slip = (base_slip * vol_mult * liq_mult).clip(0.0002, 0.0035)
    return pd.Series(dyn_slip, index=close.index, dtype=float)


def compute_omega_ratio(returns: pd.Series, threshold_daily: float = 0.0) -> float:
    """
    คำนวณ Omega Ratio: อัตราส่วนของผลรวมกำไรส่วนเกิน (Probability-Weighted Gains)
    เทียบกับผลรวมขาดทุนส่วนเกิน (Probability-Weighted Losses)
    """
    if len(returns) < 5:
        return 1.0
    diff = returns - threshold_daily
    gains = diff[diff > 0].sum()
    losses = abs(diff[diff < 0].sum())
    if losses <= 1e-9:
        return 10.0 if gains > 0 else 1.0
    return float(np.clip(gains / losses, 0.0, 20.0))


def compute_benchmark_alpha_beta(
    strat_rets: pd.Series,
    asset_close: pd.Series,
    benchmark_close: pd.Series | None = None,
) -> dict:
    """
    คำนวณค่าสถิติระดับกองทุนเทียบกับ Benchmark (S&P 500 หรือ Buy & Hold ของสินทรัพย์หากดัชนีไม่มีข้อมูลตรงวัน):
      - Beta (β)            : Cov(R_p, R_b) / Var(R_b)
      - Jensen's Alpha (α%) : [R_p_annual - (R_f + β * (R_b_annual - R_f))] * 100
      - Information Ratio   : Active Return / Tracking Error
      - Omega Ratio         : สัดส่วนพื้นที่กำไรเทียบขาดทุนทั้งหมด
    """
    if benchmark_close is not None and len(benchmark_close) >= 20:
        b_aligned = benchmark_close.reindex(asset_close.index).ffill().bfill()
        if b_aligned.isna().all():
            b_aligned = asset_close
    else:
        b_aligned = asset_close

    b_rets = b_aligned.pct_change().fillna(0.0)
    s_rets = strat_rets.reindex(asset_close.index).fillna(0.0)

    b_equity = (1.0 + b_rets).cumprod() * 100.0
    b_total_ret = float((b_equity.iloc[-1] / 100.0 - 1.0) * 100.0) if len(b_equity) > 0 else 0.0

    var_b = float(np.var(b_rets.to_numpy()))
    if var_b > 1e-10 and len(s_rets) > 10:
        cov_sb = float(np.cov(s_rets.to_numpy(), b_rets.to_numpy())[0, 1])
        beta = float(np.clip(cov_sb / var_b, -3.0, 3.0))
    else:
        beta = 1.0

    ann_s = float(s_rets.mean() * 252.0)
    ann_b = float(b_rets.mean() * 252.0)
    alpha_ann_pct = float((ann_s - (RISK_FREE_RATE + beta * (ann_b - RISK_FREE_RATE))) * 100.0)

    active_diff = s_rets - b_rets
    tracking_err = float(active_diff.std() * np.sqrt(252.0))
    info_ratio = float((ann_s - ann_b) / tracking_err) if tracking_err > 1e-6 else 0.0
    omega = compute_omega_ratio(s_rets)

    return {
        "alpha_pct": alpha_ann_pct,
        "beta": beta,
        "information_ratio": info_ratio,
        "omega_ratio": omega,
        "benchmark_ret_pct": b_total_ret,
        "benchmark_equity": b_equity,
    }


def _compute_max_streaks(trade_returns: pd.Series) -> tuple[int, int]:
    """คำนวณจำนวนครั้งที่ชนะติดต่อกันสูงสุด (Max Win Streak) และแพ้ติดต่อกันสูงสุด (Max Loss Streak)"""
    max_w, max_l = 0, 0
    cur_w, cur_l = 0, 0
    for r in trade_returns:
        if r > 0:
            cur_w += 1
            cur_l = 0
            max_w = max(max_w, cur_w)
        else:
            cur_l += 1
            cur_w = 0
            max_l = max(max_l, cur_l)
    return max_w, max_l


def extract_trade_log(
    ticker: str,
    strategy_name: str,
    close: pd.Series,
    raw_signal: pd.Series,
    atr_stop: pd.Series | None = None,
    rsi_series: pd.Series | None = None,
    fee: float = 0.001,
    capital: float = 100000.0,
) -> list[dict]:
    """
    สกัดประวัติการเทรดรายไม้ (Trade-by-Trade Log) พร้อมจุดเข้า-ออก (Buy/Sell Markers) และเหตุผลที่ออก
    """
    pos = raw_signal.shift(1).fillna(0.0) if strategy_name != "buy_hold" else raw_signal.astype(float)
    rets = close.pct_change().fillna(0.0)
    trades_diff = pos.diff().abs().fillna(0.0)
    if strategy_name == "buy_hold" and len(pos) > 0 and pos.iloc[0] > 0:
        trades_diff.iloc[0] = pos.iloc[0]
    strat_rets = (pos * rets) - (trades_diff * fee)

    in_pos = pos > 0.01
    dates = close.index
    prices = close.to_numpy()
    pos_arr = pos.to_numpy()
    s_rets = strat_rets.to_numpy()
    stops_arr = atr_stop.to_numpy() if atr_stop is not None else np.full(len(close), np.nan)
    rsi_arr = rsi_series.to_numpy() if rsi_series is not None else np.full(len(close), 50.0)

    trade_list = []
    i = 0
    n = len(close)
    trade_no = 0

    while i < n:
        if in_pos.iloc[i]:
            trade_no += 1
            start_i = i
            while i < n and in_pos.iloc[i]:
                i += 1
            end_i = min(i - 1, n - 1)

            entry_dt = dates[start_i].strftime("%Y-%m-%d")
            exit_dt = dates[end_i].strftime("%Y-%m-%d")
            entry_price = float(prices[start_i])
            exit_price = float(prices[end_i])
            hold_days = int(end_i - start_i + 1)
            avg_weight = float(pos_arr[start_i : end_i + 1].mean() * 100.0)
            net_ret_pct = float(((1.0 + s_rets[start_i : end_i + 1]).prod() - 1.0) * 100.0)
            pnl_amt = float(capital * (net_ret_pct / 100.0))

            # วิเคราะห์เหตุผลที่ออก (Exit Reason)
            if end_i == n - 1 and in_pos.iloc[-1]:
                reason = "OPEN (กำลังถือครอง)"
            else:
                stop_val = stops_arr[end_i]
                rsi_val = rsi_arr[end_i]
                if not np.isnan(stop_val) and exit_price <= stop_val * 1.01:
                    reason = "ATR Trailing Stop"
                elif rsi_val >= 68.0:
                    reason = "Take Profit (RSI Overbought)"
                elif net_ret_pct < -6.5:
                    reason = "Stop-Loss Cut"
                else:
                    reason = "Trend / Signal Reversal"

            trade_list.append({
                "ticker": ticker,
                "strategy": strategy_name,
                "trade_no": trade_no,
                "entry_date": entry_dt,
                "exit_date": exit_dt,
                "entry_idx": start_i,
                "exit_idx": end_i,
                "hold_days": hold_days,
                "entry_price": entry_price,
                "exit_price": exit_price,
                "avg_weight_pct": avg_weight,
                "net_return_pct": net_ret_pct,
                "pnl_amount": pnl_amt,
                "exit_reason": reason,
            })
        else:
            i += 1

    return trade_list


def evaluate_strategy(
    close: pd.Series,
    raw_signal: pd.Series,
    fee: float = 0.001,
    shift_signal: bool = True,
    ind: dict[str, pd.Series] | None = None,
    benchmark_close: pd.Series | None = None,
) -> dict:
    """คำนวณผลตอบแทนและความเสี่ยงเชิงลึก v5.0 (รวม Dynamic Slippage, Sortino, Omega, Jensen's Alpha, Beta, Expectancy, Payoff Ratio)"""

    rets = close.pct_change().fillna(0.0)
    pos = raw_signal.shift(1).fillna(0.0) if shift_signal else raw_signal.astype(float)

    trades = pos.diff().abs().fillna(0.0)
    if not shift_signal and pos.iloc[0] > 0:
        trades.iloc[0] = pos.iloc[0]

    # คำนวณ Dynamic Volatility-Adjusted Slippage (หากส่ง ind มาให้ใช้ ATR+Volume, มิฉะนั้นประเมินจาก Rolling Volatility)
    if ind is not None and "atr14" in ind and "vol_ratio" in ind:
        slip_series = compute_dynamic_slippage_series(close, ind)
    else:
        r_vol = rets.rolling(20, min_periods=3).std().fillna(0.015)
        slip_series = (0.0004 * (r_vol / 0.015).clip(0.5, 2.5)).clip(0.0002, 0.0020)

    total_unit_cost = fee + (slip_series if shift_signal else 0.0)
    gross_rets = pos * rets
    cost_series = trades * total_unit_cost
    strat_rets = gross_rets - cost_series

    gross_equity = (1.0 + gross_rets).cumprod() * 100.0
    equity = (1.0 + strat_rets).cumprod() * 100.0

    n_days = max(len(close), 1)
    gross_ret_pct = (gross_equity.iloc[-1] / 100.0 - 1.0) * 100.0 if len(gross_equity) > 0 else 0.0
    total_ret = (equity.iloc[-1] / 100.0 - 1.0) * 100.0 if len(equity) > 0 else 0.0
    cost_drag_pct = float(max(0.0, gross_ret_pct - total_ret))
    cagr = ((equity.iloc[-1] / 100.0) ** (252.0 / n_days) - 1.0) * 100.0 if equity.iloc[-1] > 0 else -100.0

    ann_ret = strat_rets.mean() * 252.0
    ann_vol = strat_rets.std() * np.sqrt(252.0)
    sharpe = (ann_ret - RISK_FREE_RATE) / ann_vol if ann_vol > 0 else 0.0

    downside = strat_rets[strat_rets < 0]
    down_vol = downside.std() * np.sqrt(252.0) if len(downside) > 1 else 0.0
    sortino = (ann_ret - RISK_FREE_RATE) / down_vol if down_vol > 0 else 0.0

    roll_max = equity.cummax()
    dd = (equity - roll_max) / roll_max * 100.0
    max_dd = dd.min()
    calmar = (cagr / abs(max_dd)) if max_dd < 0 else 0.0
    recovery_factor = (total_ret / abs(max_dd)) if max_dd < 0 else 0.0

    # สถิติระดับรอบเทรด (Win Rate, Profit Factor, Expectancy, Payoff Ratio, Streaks)
    in_pos = pos > 0.01
    trade_groups = (~in_pos).cumsum()[in_pos]
    if len(trade_groups) > 0:
        trade_returns = strat_rets[in_pos].groupby(trade_groups).apply(lambda r: (1.0 + r).prod() - 1.0)
        trades_count = int(len(trade_returns))
        wins = trade_returns[trade_returns > 0]
        losses = trade_returns[trade_returns <= 0]
        win_rate = float((len(wins) / trades_count) * 100.0)
        avg_win_pct = float(wins.mean() * 100.0) if len(wins) > 0 else 0.0
        avg_loss_pct = float(losses.mean() * 100.0) if len(losses) > 0 else 0.0
        expectancy_pct = float(trade_returns.mean() * 100.0)
        payoff_ratio = float(avg_win_pct / abs(avg_loss_pct)) if avg_loss_pct < 0 else (99.99 if avg_win_pct > 0 else 0.0)
        gross_win = wins.sum()
        gross_loss = abs(losses.sum())
        profit_factor = float(gross_win / gross_loss) if gross_loss > 0 else (99.99 if gross_win > 0 else 0.0)
        max_win_streak, max_loss_streak = _compute_max_streaks(trade_returns)
    else:
        trades_count = 0
        win_rate = 0.0
        avg_win_pct = 0.0
        avg_loss_pct = 0.0
        expectancy_pct = 0.0
        payoff_ratio = 0.0
        profit_factor = 0.0
        max_win_streak, max_loss_streak = 0, 0

    bm_stats = compute_benchmark_alpha_beta(strat_rets, close, benchmark_close=benchmark_close)

    return {
        "equity": equity,
        "dd": dd,
        "total_ret_pct": float(total_ret),
        "cagr_pct": float(cagr),
        "vol_pct": float(ann_vol * 100.0),
        "sharpe": float(sharpe),
        "sortino": float(sortino),
        "omega_ratio": float(bm_stats["omega_ratio"]),
        "alpha_pct": float(bm_stats["alpha_pct"]),
        "beta": float(bm_stats["beta"]),
        "information_ratio": float(bm_stats["information_ratio"]),
        "cost_drag_pct": float(cost_drag_pct),
        "calmar": float(calmar),
        "recovery_factor": float(recovery_factor),
        "max_dd_pct": float(max_dd),
        "win_rate_pct": win_rate,
        "profit_factor": profit_factor,
        "expectancy_pct": expectancy_pct,
        "payoff_ratio": payoff_ratio,
        "avg_win_pct": avg_win_pct,
        "avg_loss_pct": avg_loss_pct,
        "max_win_streak": max_win_streak,
        "max_loss_streak": max_loss_streak,
        "trades_count": trades_count,
        "exposure_pct": float(pos.mean() * 100.0),
    }


def pick_best_active_strategy(
    results: dict[str, dict],
    close: pd.Series | None = None,
    signals: dict[str, pd.Series] | None = None,
    fee: float = 0.001,
    train_ratio: float = 0.70,
    ind: dict[str, pd.Series] | None = None,
) -> str:
    """
    เลือกกลยุทธ์ Active (ไม่รวม buy_hold) โดยประเมินเฉพาะบนช่วง In-Sample (70% แรก) เท่านั้น
    เพื่อป้องกัน Selection Bias (ห้ามเลือกผู้ชนะจากผลลัพธ์ Full Period เด็ดขาด)
    """
    candidates = [k for k in results.keys() if k != "buy_hold"]
    if not candidates:
        return "buy_hold"

    if close is not None and signals is not None and len(close) >= 50:
        cut = max(30, int(len(close) * train_ratio))
        c_is = close.iloc[:cut]
        ind_is = {k: v.iloc[:cut] for k, v in ind.items()} if ind is not None else None
        is_scores = {}
        for k in candidates:
            if k in signals:
                r_is = evaluate_strategy(c_is, signals[k].iloc[:cut], fee=fee, shift_signal=True, ind=ind_is)
                is_scores[k] = r_is["sharpe"] + 0.30 * r_is["calmar"]
        if is_scores:
            return max(is_scores.keys(), key=lambda k: is_scores[k])

    return max(candidates, key=lambda k: (results[k]["sharpe"] + 0.30 * results[k]["calmar"]))

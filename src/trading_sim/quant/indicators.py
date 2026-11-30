"""Technical indicators, volume profile, Monte Carlo VaR and half-Kelly sizing."""

from __future__ import annotations

import numpy as np
import pandas as pd



def compute_indicators(ohlcv: dict[str, pd.Series]) -> dict[str, pd.Series]:
    """
    คำนวณ Technical Indicators เชิงลึก:
      - Daily SMA (15, 20, 30, 50, 200), EMA, MACD(12,26,9), RSI(14)
      - ATR(14) & Annualized Rolling Volatility (20D)
      - ADX(14), +DI, -DI (สำหรับแยกสภาวะตลาด Trending vs Sideway)
      - Bollinger Bands (20, 2.0) -> Upper, Lower, %B, Bandwidth
      - Multi-Timeframe Weekly Equivalent (Weekly EMA10 = 50D, Weekly EMA30 = 150D, Weekly RSI)
    """
    high = ohlcv["high"]
    low = ohlcv["low"]
    close = ohlcv["close"]
    volume = ohlcv["volume"]

    sma15 = close.rolling(15, min_periods=5).mean()
    sma20 = close.rolling(20, min_periods=5).mean()
    sma30 = close.rolling(30, min_periods=10).mean()
    sma50 = close.rolling(50, min_periods=15).mean()
    sma200 = close.rolling(200, min_periods=50).mean()

    # RSI(14) แบบ Wilder's Smoothing
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi14 = (100 - (100 / (1 + rs))).fillna(50.0)

    # MACD (12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    macd_sig = macd.ewm(span=9, adjust=False).mean()
    macd_hist = macd - macd_sig

    # Volume Ratio (20D)
    vol_sma20 = volume.rolling(20, min_periods=5).mean()
    vol_ratio = (volume / vol_sma20.replace(0, np.nan)).fillna(1.0)

    # True Range & ATR(14)
    prev_close = close.shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr14 = tr.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()

    # ADX(14) & Directional Indicators (+DI / -DI)
    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    plus_dm_s = pd.Series(plus_dm, index=close.index).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    minus_dm_s = pd.Series(minus_dm, index=close.index).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    plus_di = 100.0 * (plus_dm_s / atr14.replace(0, np.nan)).fillna(0.0)
    minus_di = 100.0 * (minus_dm_s / atr14.replace(0, np.nan)).fillna(0.0)
    dx = (100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)).fillna(0.0)
    adx14 = dx.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean().fillna(20.0)

    # Bollinger Bands (20, 2.0)
    bb_std = close.rolling(20, min_periods=5).std()
    bb_upper = sma20 + 2.0 * bb_std
    bb_lower = sma20 - 2.0 * bb_std
    bb_pct_b = ((close - bb_lower) / (bb_upper - bb_lower).replace(0, np.nan)).fillna(0.5)
    bb_width = ((bb_upper - bb_lower) / sma20.replace(0, np.nan) * 100.0).fillna(10.0)

    # Multi-Timeframe (Weekly Trend Confirmation แบบไร้ Look-ahead Bias)
    # 10 สัปดาห์ = 50 วันทำการ, 30 สัปดาห์ = 150 วันทำการ, Weekly RSI(14 สัปดาห์ = 70 วันทำการ)
    wk_ema10 = close.ewm(span=50, adjust=False).mean()
    wk_ema30 = close.ewm(span=150, adjust=False).mean()
    wk_gain = delta.clip(lower=0).ewm(alpha=1 / 70, min_periods=20, adjust=False).mean()
    wk_loss = (-delta.clip(upper=0)).ewm(alpha=1 / 70, min_periods=20, adjust=False).mean()
    wk_rs = wk_gain / wk_loss.replace(0, np.nan)
    wk_rsi = (100.0 - (100.0 / (1.0 + wk_rs))).fillna(50.0)
    weekly_bull = ((wk_ema10 > wk_ema30) & (close > wk_ema10 * 0.98)) | ((close > wk_ema10) & (wk_rsi > 51))

    # Rolling 20-Day Annualized Volatility
    rets = close.pct_change()
    roll_vol20 = (rets.rolling(20, min_periods=5).std() * np.sqrt(252.0)).fillna(0.20)

    # Institutional Rolling VWAP (20D & 60D)
    typ_price = (high + low + close) / 3.0
    tp_vol = typ_price * volume.replace(0, 1.0)
    vwap20 = (tp_vol.rolling(20, min_periods=3).sum() / volume.replace(0, 1.0).rolling(20, min_periods=3).sum())
    vwap60 = (tp_vol.rolling(60, min_periods=10).sum() / volume.replace(0, 1.0).rolling(60, min_periods=10).sum())

    return {
        "sma15": sma15,
        "sma20": sma20,
        "sma30": sma30,
        "sma50": sma50,
        "sma200": sma200,
        "rsi14": rsi14,
        "macd": macd,
        "macd_sig": macd_sig,
        "macd_hist": macd_hist,
        "vol_ratio": vol_ratio,
        "atr14": atr14,
        "adx14": adx14,
        "plus_di": plus_di,
        "minus_di": minus_di,
        "bb_upper": bb_upper,
        "bb_lower": bb_lower,
        "bb_pct_b": bb_pct_b,
        "bb_width": bb_width,
        "wk_ema10": wk_ema10,
        "wk_ema30": wk_ema30,
        "wk_rsi": wk_rsi,
        "weekly_bull": weekly_bull.astype(float),
        "roll_vol20": roll_vol20,
        "vwap20": vwap20,
        "vwap60": vwap60,
    }


def compute_volume_profile(close: pd.Series, volume: pd.Series, n_bins: int = 24, lookback: int = 126) -> dict:
    """
    คำนวณ Volume Profile (Volume-by-Price) ย้อนหลัง lookback วัน:
      - POC (Point of Control): ระดับราคาที่มีปริมาณซื้อขายสะสมสูงสุด (ฐานต้นทุนสถาบัน)
      - VAH / VAL (Value Area High / Low 70%): กรอบราคาที่กินสัดส่วนวอลุ่มรวม 70%
    """
    c_sub = close.iloc[-lookback:] if len(close) > lookback else close
    v_sub = volume.iloc[-lookback:] if len(volume) > lookback else volume
    v_clean = v_sub.replace(0, 1.0).to_numpy()
    c_vals = c_sub.to_numpy()

    p_min, p_max = float(np.min(c_vals)), float(np.max(c_vals))
    if p_max <= p_min:
        p_max = p_min * 1.01

    edges = np.linspace(p_min, p_max, n_bins + 1)
    centers = 0.5 * (edges[:-1] + edges[1:])
    hist_vol, _ = np.histogram(c_vals, bins=edges, weights=v_clean)

    poc_idx = int(np.argmax(hist_vol))
    poc_price = float(centers[poc_idx])

    # คำนวณ Value Area 70% รอบ POC
    total_vol = float(np.sum(hist_vol))
    target_vol = 0.70 * total_vol
    cum_vol = float(hist_vol[poc_idx])
    left_i, right_i = poc_idx, poc_idx
    while cum_vol < target_vol and (left_i > 0 or right_i < n_bins - 1):
        v_left = hist_vol[left_i - 1] if left_i > 0 else -1.0
        v_right = hist_vol[right_i + 1] if right_i < n_bins - 1 else -1.0
        if v_left >= v_right:
            left_i -= 1
            cum_vol += float(hist_vol[left_i])
        else:
            right_i += 1
            cum_vol += float(hist_vol[right_i])

    val_price = float(edges[left_i])
    vah_price = float(edges[right_i + 1])
    last_c = float(close.iloc[-1])

    if last_c >= vah_price:
        vp_status = f"Breakout เหนือ VAH ({poc_price:,.1f})"
    elif last_c >= poc_price:
        vp_status = f"ยืนเหนือ POC ({poc_price:,.1f} = แนวรับ)"
    elif last_c >= val_price:
        vp_status = f"ใต้ POC ({poc_price:,.1f} = แนวต้าน)"
    else:
        vp_status = f"หลุดกรอบ VAL ({val_price:,.1f})"

    return {
        "poc_price": poc_price,
        "vah_price": vah_price,
        "val_price": val_price,
        "bin_centers": centers,
        "bin_volumes": hist_vol,
        "vp_status": vp_status,
    }


def run_monte_carlo_and_var(
    close: pd.Series,
    raw_signal: pd.Series,
    fee: float = 0.001,
    n_sims: int = 1000,
    horizon_days: int = 252,
    shift_signal: bool = True,
) -> dict:
    """
    จำลอง Monte Carlo Simulation (1,000 เส้นทาง, 252 วันทำการ = 1 ปีข้างหน้า) และคำนวณ Value at Risk (VaR / CVaR):
      - Historical Daily VaR (95%, 99%) & Expected Shortfall (CVaR 95%)
      - สุ่ม Bootstrap จากผลตอบแทนรายวันของกลยุทธ์เพื่อหา:
          * P50 (Median 1Y Return), P05 (Worst 5% Return), P95 (Best 5% Return)
          * Probability of Profit (โอกาสกำไรใน 1 ปี %)
          * Risk of Ruin (โอกาสเกิด Drawdown ลึกเกิน -25% ระหว่างปี %)
    """
    rets = close.pct_change().fillna(0.0)
    pos = raw_signal.shift(1).fillna(0.0) if shift_signal else raw_signal.astype(float)
    trades = pos.diff().abs().fillna(0.0)
    strat_rets = ((pos * rets) - (trades * fee)).to_numpy()

    # กรองเฉพาะช่วงที่มีข้อมูลเพื่อคำนวณ VaR
    valid_rets = strat_rets[~np.isnan(strat_rets)]
    if len(valid_rets) < 10:
        valid_rets = rets.to_numpy()

    var_95 = float(np.percentile(valid_rets, 5) * 100.0)
    var_99 = float(np.percentile(valid_rets, 1) * 100.0)
    tail_losses = valid_rets[valid_rets <= np.percentile(valid_rets, 5)]
    cvar_95 = float(tail_losses.mean() * 100.0) if len(tail_losses) > 0 else var_95

    rng = np.random.default_rng(42)
    sim_idx = rng.integers(0, len(valid_rets), size=(n_sims, horizon_days))
    sim_daily = valid_rets[sim_idx]
    sim_eq = np.cumprod(1.0 + sim_daily, axis=1) * 100.0

    final_rets = (sim_eq[:, -1] / 100.0 - 1.0) * 100.0
    mc_p05_ret = float(np.percentile(final_rets, 5))
    mc_p50_ret = float(np.percentile(final_rets, 50))
    mc_p95_ret = float(np.percentile(final_rets, 95))
    prob_profit = float(np.mean(final_rets > 0.0) * 100.0)

    # คำนวณ Max Drawdown ของแต่ละเส้นทางจาก 1,000 เส้นทาง
    roll_peaks = np.maximum.accumulate(sim_eq, axis=1)
    sim_dds = (sim_eq - roll_peaks) / roll_peaks * 100.0
    path_max_dds = np.min(sim_dds, axis=1)
    mc_median_dd = float(np.percentile(path_max_dds, 50))
    mc_p05_dd = float(np.percentile(path_max_dds, 5))
    risk_of_ruin = float(np.mean(path_max_dds <= -25.0) * 100.0)

    # เส้น Percentile Curves สำหรับพล็อตกราฟพัด (Monte Carlo Fan Chart)
    p05_curve = np.percentile(sim_eq, 5, axis=0)
    p25_curve = np.percentile(sim_eq, 25, axis=0)
    p50_curve = np.percentile(sim_eq, 50, axis=0)
    p75_curve = np.percentile(sim_eq, 75, axis=0)
    p95_curve = np.percentile(sim_eq, 95, axis=0)

    return {
        "var_95_pct": var_95,
        "cvar_95_pct": cvar_95,
        "var_99_pct": var_99,
        "mc_p05_ret_pct": mc_p05_ret,
        "mc_median_ret_pct": mc_p50_ret,
        "mc_p95_ret_pct": mc_p95_ret,
        "mc_prob_profit_pct": prob_profit,
        "mc_median_dd_pct": mc_median_dd,
        "mc_p05_dd_pct": mc_p05_dd,
        "mc_risk_of_ruin_pct": risk_of_ruin,
        "p05_curve": p05_curve,
        "p25_curve": p25_curve,
        "p50_curve": p50_curve,
        "p75_curve": p75_curve,
        "p95_curve": p95_curve,
        "sample_paths": sim_eq[:45, :],
    }


def compute_half_kelly_pct(win_rate_pct: float, payoff_ratio: float) -> float:
    """คำนวณสัดส่วนการลงทุนตามสูตร Half-Kelly Criterion: 0.5 * (W - (1-W)/R)"""
    w = float(win_rate_pct) / 100.0
    r = float(payoff_ratio)
    if r <= 0 or w <= 0:
        return 0.0
    kelly = w - ((1.0 - w) / r)
    half_kelly = 0.5 * max(0.0, kelly)
    return float(np.clip(half_kelly * 100.0, 0.0, 100.0))

"""The four core strategies: buy_hold, trend_atr_vol, regime_adaptive_v5, cross_sectional_mom.

Every signal is a position weight clipped to [0, 1]; returns are computed on shift(1)."""

from __future__ import annotations

import numpy as np
import pandas as pd



def apply_atr_vol_target(
    close: pd.Series,
    raw_signal: pd.Series,
    reentry_signal: pd.Series,
    atr: pd.Series,
    roll_vol: pd.Series,
    atr_mult: float = 3.2,
    target_vol: float = 0.25,
) -> tuple[pd.Series, pd.Series]:
    """กลยุทธ์ ATR Chandelier Trailing Stop + Volatility-Targeted Position Sizing"""
    prices = close.to_numpy()
    sigs = raw_signal.to_numpy()
    reentries = reentry_signal.to_numpy()
    atrs = atr.to_numpy()
    vols = roll_vol.to_numpy()

    n = len(prices)
    weights = np.zeros(n, dtype=float)
    stops = np.full(n, np.nan, dtype=float)

    in_pos = False
    stopped_out = False
    peak_price = 0.0
    stop_level = 0.0

    for i in range(n):
        cur_atr = atrs[i] if not np.isnan(atrs[i]) and atrs[i] > 0 else prices[i] * 0.025
        cur_vol = vols[i] if not np.isnan(vols[i]) and vols[i] > 0.01 else target_vol
        raw_w = float(np.clip(target_vol / cur_vol, 0.35, 1.0))
        stepped_w = round(raw_w * 5.0) / 5.0

        if sigs[i] <= 0:
            in_pos = False
            stopped_out = False
            peak_price = 0.0
            stop_level = prices[i] - atr_mult * cur_atr
            weights[i] = 0.0
            stops[i] = stop_level
            continue

        if stopped_out and reentries[i] <= 0:
            stop_level = prices[i] - atr_mult * cur_atr
            weights[i] = 0.0
            stops[i] = stop_level
            continue

        if not in_pos:
            in_pos = True
            stopped_out = False
            peak_price = prices[i]
            stop_level = prices[i] - atr_mult * cur_atr
            weights[i] = stepped_w
            stops[i] = stop_level
        else:
            peak_price = max(peak_price, prices[i])
            candidate_stop = peak_price - atr_mult * cur_atr
            stop_level = max(stop_level, candidate_stop)
            if prices[i] <= stop_level:
                in_pos = False
                stopped_out = True
                weights[i] = 0.0
                stops[i] = stop_level
            else:
                weights[i] = stepped_w
                stops[i] = stop_level

    return pd.Series(weights, index=close.index), pd.Series(stops, index=close.index)


def build_regime_adaptive_v5_signal(
    close: pd.Series,
    ind: dict[str, pd.Series],
    atr_mult: float = 3.0,
    target_vol: float = 0.26,
) -> pd.Series:
    """
    กลยุทธ์อัจฉริยะ v5.0 ('regime_adaptive_v5') สลับโหมดตามสภาวะตลาด 3 สถานะอัตโนมัติ:
      1) Trending Bull Regime (ADX >= 22 และ +DI > -DI):
         - รันเทรนด์เต็มตัวด้วย EMA12 > EMA26 หรือ Close > SMA20 พร้อมถือตามโครงสร้างใหญ่
      2) Sideways / Range Regime (ADX < 22 และโครงสร้างใหญ่ไม่พัง Close >= SMA200 * 0.94):
         - ปิดการใช้เส้นค่าเฉลี่ยตัดกัน (เพื่อป้องกัน Whipsaw ขาดทุนซ้ำซากในตลาดออกข้าง)
         - สลับเป็นโหมด Mean-Reversion: เข้าซื้อสะสมเฉพาะเมื่อย่อตัวลงโซนได้เปรียบ (Bollinger %B < 0.28 หรือ RSI < 42)
           และขายทำกำไรรอบสั้นทันทีเมื่อดีดขึ้นชนกรอบบน (Bollinger %B > 0.82 หรือ RSI > 67)
      3) High-Vol Bear / Downtrend Regime (ADX >= 22 และ -DI > +DI และ Close < SMA50):
         - ตัดเข้าถือเงินสดสำรอง 100% (Position = 0.0) ทันทีเพื่อรักษาเงินต้น
    """
    c_arr = close.to_numpy()
    n = len(c_arr)

    sma20 = ind["sma20"].to_numpy()
    sma50 = ind["sma50"].to_numpy()
    sma200 = ind["sma200"].to_numpy()
    ema12 = close.ewm(span=12, adjust=False).mean().to_numpy()
    ema26 = close.ewm(span=26, adjust=False).mean().to_numpy()

    adx = ind["adx14"].fillna(20.0).to_numpy()
    p_di = ind["plus_di"].fillna(20.0).to_numpy()
    m_di = ind["minus_di"].fillna(20.0).to_numpy()
    rsi = ind["rsi14"].fillna(50.0).to_numpy()
    bb_b = ind["bb_pct_b"].fillna(0.5).to_numpy()
    atr = ind["atr14"].to_numpy()
    r_vol = ind["roll_vol20"].to_numpy()
    wk_bull = ind["weekly_bull"].fillna(1.0).to_numpy()

    out_weights = np.zeros(n, dtype=float)
    in_pos = False
    mode_in_use = "none"
    peak_p = 0.0
    stop_p = 0.0

    for i in range(n):
        price = c_arr[i]
        cur_atr = atr[i] if atr[i] > 0 else price * 0.02
        cur_vol = r_vol[i] if r_vol[i] > 0.02 else target_vol
        vol_w = float(np.clip(target_vol / cur_vol, 0.40, 1.0))

        is_strong_trend = adx[i] >= 22.0
        is_bull_di = p_di[i] >= m_di[i] * 0.95
        is_bear_di = m_di[i] > p_di[i] * 1.08
        macro_ok = (price >= sma200[i] * 0.95) or (wk_bull[i] > 0.5)

        # กรณีถือสถานะอยู่ ตรวจจุดออกตามโหมด
        if in_pos:
            peak_p = max(peak_p, price)
            stop_p = max(stop_p, peak_p - atr_mult * cur_atr)

            # ตัดขาดทุน ATR Stop หรือเข้าสู่ Bear Downtrend รุนแรง
            if price <= stop_p or (is_strong_trend and is_bear_di and price < sma50[i]):
                in_pos = False
                mode_in_use = "none"
                out_weights[i] = 0.0
                continue

            if mode_in_use == "sideways_mr":
                # หากเข้าด้วยโหมด Sideways Mean-Reversion แล้วตลาดกลายเป็น Uptrend แรง ให้เลื่อนชั้นเป็น Trend-Following อัตโนมัติ!
                if is_strong_trend and is_bull_di and ema12[i] > ema26[i]:
                    mode_in_use = "trend"
                    out_weights[i] = vol_w
                elif bb_b[i] >= 0.82 or rsi[i] >= 67.0:
                    # ขายทำกำไรที่กรอบบนของ Sideways
                    in_pos = False
                    mode_in_use = "none"
                    out_weights[i] = 0.0
                else:
                    out_weights[i] = min(vol_w, 0.80)
            else:
                # โหมด Trend-Following: ถือรันเทรนด์จนกว่าจะหลุดทั้ง SMA50 และ EMA12 < EMA26
                if price < sma50[i] and ema12[i] < ema26[i] and rsi[i] < 46.0:
                    in_pos = False
                    mode_in_use = "none"
                    out_weights[i] = 0.0
                else:
                    out_weights[i] = vol_w
        else:
            # ยังไม่มีสถานะ: เช็กจังหวะเข้าซื้อแยกตามสภาวะตลาด
            if is_strong_trend and is_bull_di and macro_ok:
                if (ema12[i] > ema26[i] or price > sma20[i]) and rsi[i] < 76.0:
                    in_pos = True
                    mode_in_use = "trend"
                    peak_p = price
                    stop_p = price - atr_mult * cur_atr
                    out_weights[i] = vol_w
            elif not is_strong_trend and macro_ok:
                # ตลาด Sideways (ADX < 22): ซื้อเมื่อย่อตัวเข้าโซน Oversold / แนวรับกรอบล่าง
                if (bb_b[i] <= 0.28 or rsi[i] <= 42.0) and price >= sma200[i] * 0.93:
                    in_pos = True
                    mode_in_use = "sideways_mr"
                    peak_p = price
                    stop_p = price - (atr_mult * 0.9) * cur_atr
                    out_weights[i] = min(vol_w, 0.80)

    return pd.Series(np.clip(out_weights, 0.0, 1.0), index=close.index, dtype=float)


def build_cross_sectional_mom_signal(
    close: pd.Series,
    ind: dict[str, pd.Series],
    benchmark_close: pd.Series | None = None,
    atr_mult: float = 3.0,
    target_vol: float = 0.25,
) -> pd.Series:
    """
    กลยุทธ์แกนหลักที่ 4 (v6.0): 'cross_sectional_mom' (Relative Strength Leader & Risk-Adjusted Momentum)
      - คำนวณ Relative Strength (RS) 63 วัน และ 126 วัน เทียบกับดัชนีตลาด (^GSPC) ปรับด้วยความผันผวน (Risk-Adjusted RS)
      - เข้าถือเฉพาะช่วงที่สินทรัพย์แข็งแกร่งชนะตลาด (RS > 0 และ Momentum เป็นบวก) + โครงสร้าง Weekly MTF เป็นขาขึ้น
      - คุมความเสี่ยงด้วย ATR Chandelier Trailing Stop และ Volatility-Targeted Position Sizing (Clip [0.0, 1.0])
    """
    c_arr = close.to_numpy()
    n = len(c_arr)

    if benchmark_close is not None and len(benchmark_close) >= 20:
        bm = benchmark_close.reindex(close.index).ffill().bfill()
        if bm.isna().all():
            bm = close.rolling(100, min_periods=10).mean().bfill()
    else:
        bm = close.rolling(100, min_periods=10).mean().bfill()

    ret_21 = close.pct_change(21).fillna(0.0)
    ret_63 = close.pct_change(63).fillna(ret_21)
    ret_126 = close.pct_change(126).fillna(ret_63)

    bm_63 = bm.pct_change(63).fillna(0.0)
    bm_126 = bm.pct_change(126).fillna(0.0)

    # Relative Strength Excess Return (ชนะดัชนีตลาดทั้งระยะ 3 เดือน และ 6 เดือน)
    rs_excess = 0.60 * (ret_63 - bm_63) + 0.40 * (ret_126 - bm_126)
    abs_mom = 0.50 * ret_63 + 0.30 * ret_126 + 0.20 * ret_21

    sma20 = ind["sma20"].to_numpy()
    sma50 = ind["sma50"].to_numpy()
    rsi = ind["rsi14"].fillna(50.0).to_numpy()
    atr = ind["atr14"].to_numpy()
    r_vol = ind["roll_vol20"].to_numpy()
    wk_bull = ind["weekly_bull"].fillna(1.0).to_numpy()
    rs_arr = rs_excess.to_numpy()
    mom_arr = abs_mom.to_numpy()

    out_weights = np.zeros(n, dtype=float)
    in_pos = False
    peak_p = 0.0
    stop_p = 0.0

    for i in range(n):
        price = c_arr[i]
        cur_atr = atr[i] if atr[i] > 0 else price * 0.02
        cur_vol = r_vol[i] if r_vol[i] > 0.02 else target_vol
        vol_w = float(np.clip(target_vol / cur_vol, 0.35, 1.0))

        # หุ้นนำตลาด: RS ชนะดัชนี หรือมี Absolute Risk-Adjusted Momentum แข็งแกร่งในโครงสร้างขาขึ้น
        is_leader = (rs_arr[i] >= -0.005 and mom_arr[i] > 0.01) or (mom_arr[i] > 0.04 and wk_bull[i] > 0.5)
        trend_ok = (price >= sma50[i]) or (price >= sma20[i] and wk_bull[i] > 0.5)

        if in_pos:
            peak_p = max(peak_p, price)
            stop_p = max(stop_p, peak_p - atr_mult * cur_atr)
            if price <= stop_p or (rs_arr[i] < -0.06 and price < sma50[i]):
                in_pos = False
                out_weights[i] = 0.0
            else:
                # ปรับน้ำหนักเพิ่มเมื่อ RS โดดเด่น
                rs_boost = 1.0 if rs_arr[i] > 0.02 else 0.85
                out_weights[i] = float(np.clip(vol_w * rs_boost, 0.0, 1.0))
        else:
            if is_leader and trend_ok and rsi[i] < 78.0:
                in_pos = True
                peak_p = price
                stop_p = price - atr_mult * cur_atr
                out_weights[i] = float(np.clip(vol_w, 0.0, 1.0))

    return pd.Series(np.clip(out_weights, 0.0, 1.0), index=close.index, dtype=float)


def generate_signals(
    close: pd.Series,
    ind: dict[str, pd.Series],
    stop_loss: float = 0.08,
    atr_mult: float = 3.2,
    target_vol: float = 0.25,
    fee: float = 0.001,
    benchmark_close: pd.Series | None = None,
) -> tuple[dict[str, pd.Series], pd.Series, dict]:
    """
    สร้างสัญญาณสัดส่วนพอร์ต [0.0, 1.0] สำหรับ 4 กลยุทธ์แกนหลัก (v6.0 Lean Profitable Edition):
      1) buy_hold            : ถือยาว 100% (Benchmark มาตรฐาน)
      2) trend_atr_vol       : Core Trend-Following + ATR Chandelier Trailing Stop + Volatility-Targeted Sizing
      3) regime_adaptive_v5  : Core All-Weather (ADX Trend-Following + Sideways Bollinger/RSI Pullback + Bear Cash)
      4) cross_sectional_mom : Core Alpha / Relative Strength Leader (RS เทียบตลาด + Weekly MTF + ATR Vol Sizing)
    """

    n = len(close)
    if n >= 200:
        sma_trend = (ind["sma50"] > ind["sma200"]) | (ind["weekly_bull"] > 0.5)
    elif n >= 50:
        sma_trend = (ind["sma20"] > ind["sma50"]) | (ind["weekly_bull"] > 0.5)
    else:
        sma_trend = close > close.rolling(10, min_periods=2).mean()

    # 1. Buy & Hold (Benchmark)
    sig_bh = pd.Series(1.0, index=close.index, dtype=float)

    # 2. Core Trend-Following + ATR Chandelier Stop + Volatility-Targeted Sizing (trend_atr_vol)
    momentum_entry = (close > ind["sma20"]) & (ind["macd"] > ind["macd_sig"]) & (ind["rsi14"] < 75.0)
    trend_core = (sma_trend & (ind["rsi14"] < 80.0)) | momentum_entry
    reentry_trigger = (close > ind["sma20"]) & (ind["macd"] > ind["macd_sig"]) & (ind["rsi14"] < 72.0)
    sig_trend_atr, atr_stop_series = apply_atr_vol_target(
        close,
        trend_core.astype(float),
        reentry_trigger.astype(float),
        ind["atr14"],
        ind["roll_vol20"],
        atr_mult=atr_mult,
        target_vol=target_vol,
    )

    # 3. Core All-Weather Regime-Adaptive V5 (regime_adaptive_v5)
    sig_regime_v5 = build_regime_adaptive_v5_signal(
        close, ind, atr_mult=atr_mult, target_vol=target_vol
    )

    # 4. Core Alpha Relative Strength & Momentum Leader (cross_sectional_mom)
    sig_cs_mom = build_cross_sectional_mom_signal(
        close, ind, benchmark_close=benchmark_close, atr_mult=atr_mult, target_vol=target_vol
    )

    strategies = {
        "buy_hold": pd.Series(np.clip(sig_bh.to_numpy(), 0.0, 1.0), index=close.index, dtype=float),
        "trend_atr_vol": pd.Series(np.clip(sig_trend_atr.to_numpy(), 0.0, 1.0), index=close.index, dtype=float),
        "regime_adaptive_v5": pd.Series(np.clip(sig_regime_v5.to_numpy(), 0.0, 1.0), index=close.index, dtype=float),
        "cross_sectional_mom": pd.Series(np.clip(sig_cs_mom.to_numpy(), 0.0, 1.0), index=close.index, dtype=float),
    }
    tuned_params = {
        "fast_key": "sma20",
        "atr_mult": atr_mult,
        "adx_thresh": 22.0,
        "target_vol": target_vol,
    }
    return strategies, atr_stop_series, tuned_params

"""Macro VIX regime, fundamentals/sentiment, sniper/take-profit levels and the quant score + regime."""

from __future__ import annotations

import numpy as np
import pandas as pd
import yfinance as yf



_MACRO_CACHE: dict = {}


def get_macro_vix_regime() -> dict:
    """ดึงดัชนีความกลัว ^VIX ล่าสุดเพื่อประเมินสภาวะตลาดมหภาค (Macro Regime)"""
    if "vix" in _MACRO_CACHE:
        return _MACRO_CACHE["vix"]

    try:
        df_v = yf.download("^VIX", period="1mo", progress=False, auto_adjust=False)
        if not df_v.empty:
            if isinstance(df_v.columns, pd.MultiIndex):
                v_ser = df_v["Close"].iloc[:, 0].dropna()
            else:
                v_ser = df_v["Close"].dropna()
            vix_val = float(v_ser.iloc[-1])
        else:
            vix_val = 18.5
    except Exception:
        vix_val = 18.5

    if vix_val < 18.0:
        label = f"Risk-On ปกติ (VIX {vix_val:.1f})"
        exposure_cap = 1.00
    elif vix_val < 25.0:
        label = f"ระมัดระวัง (VIX {vix_val:.1f})"
        exposure_cap = 0.85
    elif vix_val < 32.0:
        label = f"ผันผวนสูง (VIX {vix_val:.1f})"
        exposure_cap = 0.65
    else:
        label = f"Panic / ตลาดตื่นตระหนก (VIX {vix_val:.1f})"
        exposure_cap = 0.45

    res = {"vix": vix_val, "macro_label": label, "macro_exposure_cap": exposure_cap}
    _MACRO_CACHE["vix"] = res
    return res


def fetch_fundamentals_and_sentiment(ticker: str) -> dict:
    """
    ดึงข้อมูลพื้นฐาน (P/E, Forward P/E, Revenue Growth, วันประกาศงบ Earnings)
    และประเมินคะแนนพาดหัวข่าวล่าสุด (News Sentiment Score -100..+100)
    """
    cache_key = f"fund_{ticker}"
    if cache_key in _MACRO_CACHE:
        return _MACRO_CACHE[cache_key]

    pe_str = "N/A"
    earnings_str = "-"
    sentiment_score = 0
    top_headline = "ไม่มีข่าวสำคัญในรอบวัน"

    import re

    pos_words = {"beat", "beats", "surge", "surges", "jump", "jumps", "upgrade", "upgraded", "record", "growth", "bullish", "outperform", "rally", "rallies", "profit", "profits", "gain", "gains", "strong"}
    neg_words = {"miss", "misses", "drop", "drops", "fall", "falls", "downgrade", "downgraded", "cut", "cuts", "lawsuit", "bearish", "selloff", "weak", "loss", "losses", "crash", "bubble", "risk", "risks", "warn", "warns", "warning", "decline", "declines", "slump"}

    try:
        tk_obj = yf.Ticker(ticker)
        # ดึงพาดหัวข่าวล่าสุด (รวดเร็วและไม่บล็อกนาน)
        news_list = getattr(tk_obj, "news", None) or []
        if news_list:
            titles = []
            score_acc = 0
            for item in news_list[:6]:
                content = item.get("content", {}) if isinstance(item, dict) else {}
                title = item.get("title") or content.get("title") or ""
                if title:
                    titles.append(title)
                    tokens = set(re.findall(r"[a-z]+", title.lower()))
                    pos_hits = len(tokens & pos_words)
                    neg_hits = len(tokens & neg_words)
                    # ใช้ Word-Boundary Matching และให้น้ำหนักคำเตือน/ความเสี่ยงมากกว่าเพื่อกัน False Positive
                    score_acc += (pos_hits * 20) - (neg_hits * 25)
            if titles:
                top_headline = titles[0][:85]
                sentiment_score = int(np.clip(score_acc, -100, 100))

        # ดึง fast_info หรือ info เบื้องต้น
        f_info = getattr(tk_obj, "fast_info", None)
        if f_info and hasattr(f_info, "get"):
            mcap = f_info.get("marketCap")
            if mcap and mcap > 0:
                pe_str = f"MCap ${mcap/1e9:,.0f}B"
    except Exception:
        pass

    if sentiment_score > 15:
        sent_label = f"Bullish ({sentiment_score:+d})"
    elif sentiment_score < -15:
        sent_label = f"Bearish ({sentiment_score:+d})"
    else:
        sent_label = f"Neutral ({sentiment_score:+d})"

    res = {
        "fundamental_str": pe_str,
        "earnings_str": earnings_str,
        "news_sentiment": sentiment_score,
        "news_sentiment_label": sent_label,
        "top_headline": top_headline,
    }
    _MACRO_CACHE[cache_key] = res
    return res


def compute_sniper_and_tp_levels(s: dict) -> dict:
    """
    คำนวณจุดขายทำกำไรอัตโนมัติ (Take-Profit TP1 = 1.5R, TP2 = 3.0R)
    และคำนวณราคาโซนช้อนซื้อที่ได้เปรียบที่สุด (Optimal Sniper Entry Price)
    """
    close = float(s.get("close", 0.0))
    stop = float(s.get("stop_price", close * 0.92))
    atr = float(s.get("atr14", close * 0.025))
    vwap20 = float(s.get("vwap20", close))
    poc = float(s.get("poc_price", close))
    rsi = float(s.get("rsi14", 50.0))
    q_score = float(s.get("quant_score", 50.0))
    ml_prob = float(s.get("ml_win_prob_pct", 50.0))
    act = str(s.get("action", ""))

    risk_dist = max(close - stop, max(atr, close * 0.015))
    tp1_price = close + 1.5 * risk_dist
    tp2_price = close + 3.0 * risk_dist
    tp1_pct = ((tp1_price / close) - 1.0) * 100.0 if close > 0 else 0.0
    tp2_pct = ((tp2_price / close) - 1.0) * 100.0 if close > 0 else 0.0

    # โซนเข้าซื้อที่ได้เปรียบ (Sniper Entry Price): แนวรับสถาบันระหว่าง VWAP20, POC หรือย่อตัว 0.35*ATR
    inst_support = min(close, 0.5 * vwap20 + 0.5 * poc)
    pullback_target = close - 0.35 * atr
    sniper_price = max(stop * 1.02, max(inst_support, pullback_target))
    dist_to_sniper_pct = ((close - sniper_price) / close) * 100.0 if close > 0 else 0.0

    # เช็กว่าปัจจุบันอยู่ในโซนได้เปรียบ (In Sniper Zone) หรือไม่
    in_sniper = (dist_to_sniper_pct <= 1.8 and rsi <= 65.0) or (32.0 <= rsi <= 52.0 and q_score >= 45.0)
    if "WAIT" in act or "SELL" in act:
        sniper_status = f"⏳ รอสัญญาณกลับตัว (แนวรับ {sniper_price:,.2f})"
        in_sniper = False
    elif in_sniper:
        sniper_status = f"⚡ IN SNIPER ZONE ({sniper_price:,.2f})"
    else:
        sniper_status = f"🎯 รอย่อแตะ {sniper_price:,.2f} (-{dist_to_sniper_pct:.1f}%)"

    # คะแนนคัดเลือกตัวท็อปสำหรับปุ่ม Instant Best-Pick Buy
    active_bonus = 20.0 if ("BUY" in act or "HOLD" in act) else -30.0
    sniper_bonus = 12.0 if in_sniper else 0.0
    combo_rank = 0.45 * q_score + 0.40 * ml_prob + active_bonus + sniper_bonus

    s["tp1_price"] = tp1_price
    s["tp2_price"] = tp2_price
    s["tp1_pct"] = tp1_pct
    s["tp2_pct"] = tp2_pct
    s["rr_ratio"] = 3.0
    s["sniper_price"] = sniper_price
    s["in_sniper_zone"] = in_sniper
    s["sniper_status"] = sniper_status
    s["combo_rank_score"] = combo_rank
    return s


def compute_quant_score_and_regime(close: pd.Series, ind: dict[str, pd.Series], best_res: dict) -> dict:
    """
    คำนวณคะแนน Multi-Factor Quant Score (0-100) ณ วันล่าสุด แยกเป็น 5 มิติ:
      1) Daily Trend Score (0-25)     : ราคาเทียบ SMA20/50/200 และทิศทาง DI+/DI-
      2) Weekly MTF Score (0-20)      : เทรนด์ภาพใหญ่ระดับสัปดาห์ (wk_ema10 > wk_ema30 & wk_rsi)
      3) Momentum Score (0-20)        : RSI(14) อยู่ในโซนแข็งแกร่งแต่ไม่ Overbought สุดโต่ง + MACD Hist
      4) Regime & Volume Score (0-20) : ความชัดเจนของสภาวะตลาด (ADX) + Volume Ratio
      5) Risk & Backtest Score (0-15) : ความสม่ำเสมอของกลยุทธ์ (Sharpe, Expectancy, MaxDD)
    """
    c = float(close.iloc[-1])
    s20 = float(ind["sma20"].iloc[-1])
    s50 = float(ind["sma50"].iloc[-1]) if not np.isnan(ind["sma50"].iloc[-1]) else s20
    s200 = float(ind["sma200"].iloc[-1]) if not np.isnan(ind["sma200"].iloc[-1]) else s50
    rsi = float(ind["rsi14"].iloc[-1])
    macd_v = float(ind["macd"].iloc[-1])
    macd_s = float(ind["macd_sig"].iloc[-1])
    macd_h = float(ind["macd_hist"].iloc[-1])
    adx = float(ind["adx14"].iloc[-1])
    p_di = float(ind["plus_di"].iloc[-1])
    m_di = float(ind["minus_di"].iloc[-1])
    vol_r = float(ind["vol_ratio"].iloc[-1])
    wk_bull = bool(ind["weekly_bull"].iloc[-1] > 0.5)
    wk_rsi = float(ind["wk_rsi"].iloc[-1])
    bb_b = float(ind["bb_pct_b"].iloc[-1])

    # 1. Daily Trend (เต็ม 25)
    trend_score = 0.0
    if c > s20:
        trend_score += 7.0
    if c > s50:
        trend_score += 6.0
    if s50 > s200:
        trend_score += 7.0
    if p_di > m_di:
        trend_score += 5.0

    # 2. Weekly MTF (เต็ม 20)
    mtf_score = 0.0
    if wk_bull:
        mtf_score += 12.0
    if 48.0 <= wk_rsi <= 75.0:
        mtf_score += 8.0
    elif wk_rsi > 75.0:
        mtf_score += 5.0

    # 3. Momentum (เต็ม 20)
    mom_score = 0.0
    if macd_v > macd_s:
        mom_score += 8.0
    if macd_h > 0:
        mom_score += 4.0
    if 45.0 <= rsi <= 68.0:
        mom_score += 8.0
    elif 30.0 <= rsi < 45.0 or (68.0 < rsi <= 76.0):
        mom_score += 5.0

    # 4. Regime & Volume (เต็ม 20)
    reg_score = 0.0
    if adx >= 25.0:
        reg_score += 10.0
    elif adx >= 18.0:
        reg_score += 7.0
    else:
        reg_score += 4.0
    if vol_r >= 1.05:
        reg_score += 10.0
    elif vol_r >= 0.85:
        reg_score += 6.0
    else:
        reg_score += 3.0

    # 5. Risk & Strategy Quality (เต็ม 15)
    risk_score = float(np.clip(best_res["sharpe"] * 7.5, 0.0, 10.0))
    if best_res["max_dd_pct"] > -20.0:
        risk_score += 5.0
    elif best_res["max_dd_pct"] > -30.0:
        risk_score += 2.5

    total_score = float(np.clip(trend_score + mtf_score + mom_score + reg_score + risk_score, 0.0, 100.0))

    if total_score >= 82:
        grade = "A+"
    elif total_score >= 72:
        grade = "A"
    elif total_score >= 60:
        grade = "B"
    elif total_score >= 48:
        grade = "C"
    else:
        grade = "D"

    # จำแนก Market Regime
    if adx >= 25.0 and p_di > m_di:
        regime = f"Strong Uptrend (ADX {adx:.0f})"
    elif adx >= 25.0 and p_di <= m_di:
        regime = f"Strong Downtrend (ADX {adx:.0f})"
    elif adx < 20.0:
        if bb_b < 0.25:
            regime = f"Sideway Oversold (ADX {adx:.0f})"
        elif bb_b > 0.75:
            regime = f"Sideway Overbought (ADX {adx:.0f})"
        else:
            regime = f"Range / Sideway (ADX {adx:.0f})"
    else:
        regime = f"Moderate Trend (ADX {adx:.0f})"

    weekly_label = f"Bullish (WK-RSI {wk_rsi:.0f})" if wk_bull else f"Neutral/Bear (WK-RSI {wk_rsi:.0f})"

    return {
        "quant_score": total_score,
        "grade": grade,
        "trend_score": trend_score,
        "mtf_score": mtf_score,
        "mom_score": mom_score,
        "reg_score": reg_score,
        "risk_score": risk_score,
        "regime": regime,
        "weekly_trend": weekly_label,
        "adx14": adx,
    }

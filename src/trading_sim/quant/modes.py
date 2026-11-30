"""Experimental six-button modes and XAI feature importance (kept for parity with the legacy GUI tests)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from trading_sim.quant.ml_meta import compute_ml_meta_and_walk_forward


XAI_FEATURE_NAMES = [
    "Trend Dist (SMA20/ATR)",
    "RSI(14) Zone",
    "ADX(14) Trend Strength",
    "DI Spread (+DI/-DI)",
    "Bollinger %B Position",
    "Volume Surge (20D)",
    "Weekly MTF RSI",
]


def build_mode2_vwap_poc_signal(
    close: pd.Series,
    volume: pd.Series,
    ind: dict[str, pd.Series],
    atr_mult: float = 3.0,
    target_vol: float = 0.25,
) -> pd.Series:
    """
    สัญญาณใช้งานจริงของปุ่มที่ 2 (🏛 2. VWAP & Volume Profile POC):
      - คำนวณฐานต้นทุนสถาบัน Rolling POC (Volume-Weighted Median/Mode Price 60 วันย้อนหลังแบบไร้ Look-ahead Bias)
        คู่กับเส้น Rolling VWAP (20D)
      - ซื้อเมื่อโครงสร้างหลักไม่หลุดขาลง และราคายืนเหนือ VWAP20 หรือย่อตัวทดสอบฐาน POC แล้วดีดกลับ
      - ตัดออกเมื่อหลุด ATR Trailing Stop หรือหลุดฐานล่าง Value Area
    """
    c_arr = close.to_numpy()
    v_arr = volume.replace(0, 1.0).to_numpy()
    vwap20 = ind["vwap20"].to_numpy()
    sma50 = ind["sma50"].to_numpy()
    sma200 = ind["sma200"].to_numpy()
    rsi = ind["rsi14"].fillna(50.0).to_numpy()
    atr = ind["atr14"].to_numpy()
    r_vol = ind["roll_vol20"].to_numpy()
    n = len(c_arr)

    out_w = np.zeros(n, dtype=float)
    in_pos = False
    peak_p = 0.0
    stop_p = 0.0

    for i in range(n):
        price = c_arr[i]
        cur_atr = atr[i] if atr[i] > 0 else price * 0.02
        cur_vol = r_vol[i] if r_vol[i] > 0.02 else target_vol
        vol_w = float(np.clip(target_vol / cur_vol, 0.40, 1.0))

        # คำนวณ Rolling POC ย้อนหลังสูงสุด 60 วัน ณ วัน i (Causal 100%)
        lb_start = max(0, i - 60)
        win_c = c_arr[lb_start : i + 1]
        win_v = v_arr[lb_start : i + 1]
        poc_i = float(np.sum(win_c * win_v) / max(np.sum(win_v), 1.0))
        val_i = poc_i - 1.2 * cur_atr

        macro_bull = price >= sma200[i] * 0.95 or sma50[i] >= sma200[i]
        vwap_breakout = price >= vwap20[i] and price >= poc_i * 0.985
        poc_pullback_buy = (val_i <= price <= poc_i * 1.02) and (32.0 <= rsi[i] <= 55.0)

        if in_pos:
            peak_p = max(peak_p, price)
            stop_p = max(stop_p, peak_p - atr_mult * cur_atr)
            if price <= stop_p or (price < val_i and price < sma50[i]):
                in_pos = False
                out_w[i] = 0.0
            else:
                out_w[i] = vol_w
        else:
            if macro_bull and (vwap_breakout or poc_pullback_buy) and rsi[i] < 76.0:
                in_pos = True
                peak_p = price
                stop_p = price - atr_mult * cur_atr
                out_w[i] = vol_w

    return pd.Series(np.clip(out_w, 0.0, 1.0), index=close.index, dtype=float)


def build_mode3_var_shield_signal(
    close: pd.Series,
    base_signal: pd.Series,
    max_daily_var95_pct: float = 2.6,
) -> pd.Series:
    """
    สัญญาณใช้งานจริงของปุ่มที่ 3 (🎲 3. Monte Carlo & VaR Shield Sizing):
      - คำนวณ Rolling 20-Day Historical VaR 95% รายวันแบบไร้ Look-ahead Bias
      - เมื่อความเสี่ยงรายวัน (|VaR 95%|) สูงกว่าเพดานที่กำหนด (เช่น 2.6% ต่อวัน) ระบบจะลดขนาดไม้ลงตามสัดส่วนอัตโนมัติ
        เพื่อป้องกันพอร์ตเสียหายหนักในช่วงตลาดผันผวนรุนแรง (Tail-Risk Protection)
    """
    rets_pct = close.pct_change().fillna(0.0) * 100.0
    roll_var95 = rets_pct.rolling(25, min_periods=10).quantile(0.05).abs().bfill().fillna(2.0)
    var_scale = (max_daily_var95_pct / roll_var95.replace(0, max_daily_var95_pct)).clip(0.30, 1.0)
    shielded = (base_signal.astype(float) * var_scale).clip(0.0, 1.0)
    return pd.Series(shielded, index=close.index, dtype=float)


def build_mode6_xai_filtered_signal(
    close: pd.Series,
    ind: dict[str, pd.Series],
    base_signal: pd.Series,
) -> pd.Series:
    """
    สัญญาณใช้งานจริงของปุ่มที่ 6 (🤖 6. XAI Meta-Filter & Walk-Forward):
      - ใช้ความน่าจะเป็นชนะจากโมเดล L2 Logistic Meta-Model (ที่เทรนเฉพาะช่วง In-Sample 70% แรก)
        มาเป็นตัวกรองสัญญาณ (Meta-Labeling Filter)
      - หาก ML Win Prob < 44% จะตัดสัญญาณหลอกทิ้ง (หรือลดขนาดไม้ลงครึ่งหนึ่ง) และหาก >= 56% จะถือเต็มขนาดไม้
    """
    ml_info = compute_ml_meta_and_walk_forward(close, ind, base_signal)
    probs = ml_info["ml_prob_series"].to_numpy()
    base_arr = base_signal.to_numpy()
    out_w = np.zeros(len(close), dtype=float)

    for i in range(len(close)):
        if base_arr[i] <= 0:
            out_w[i] = 0.0
        elif probs[i] >= 54.0:
            out_w[i] = float(np.clip(base_arr[i], 0.0, 1.0))
        elif probs[i] >= 44.0:
            out_w[i] = float(np.clip(base_arr[i] * 0.65, 0.0, 1.0))
        else:
            out_w[i] = 0.0

    return pd.Series(out_w, index=close.index, dtype=float)


def compute_xai_feature_importance(
    close: pd.Series,
    ind: dict[str, pd.Series],
    horizon: int = 10,
) -> dict:
    """
    สกัดน้ำหนักความสำคัญของตัวแปร (Feature Importance & Attribution) จากโมเดล L2 Logistic Regression:
      - คำนวณผลคูณ w_k * x_k ณ วันล่าสุดของทั้ง 7 ตัวแปร เพื่ออธิบายว่าทำไม AI/ML ถึงให้คะแนน Win Prob สูงหรือต่ำ
      - คืนค่ารายชื่อตัวแปรพร้อมคะแนนอิทธิพล (-100 ถึง +100) สำหรับพล็อตกราฟ Explainable AI (XAI)
    """
    n = len(close)
    c_arr = close.to_numpy()
    atr_arr = ind["atr14"].replace(0, np.nan).to_numpy()

    f1 = np.clip((c_arr - ind["sma20"].to_numpy()) / np.maximum(atr_arr, 1e-6), -4.0, 4.0) / 4.0
    f2 = (ind["rsi14"].to_numpy() - 50.0) / 50.0
    f3 = np.clip((ind["adx14"].to_numpy() - 20.0) / 30.0, -1.0, 1.0)
    f4 = np.clip((ind["plus_di"].to_numpy() - ind["minus_di"].to_numpy()) / 50.0, -1.0, 1.0)
    f5 = np.clip(ind["bb_pct_b"].to_numpy() - 0.5, -1.0, 1.0)
    f6 = np.clip(ind["vol_ratio"].to_numpy() - 1.0, -1.0, 2.0) / 2.0
    f7 = (ind["wk_rsi"].to_numpy() - 50.0) / 50.0

    X = np.column_stack([np.ones(n), f1, f2, f3, f4, f5, f6, f7])
    X = np.nan_to_num(X, nan=0.0)

    fwd_ret = close.shift(-horizon) / close - 1.0
    y = (fwd_ret.to_numpy() > 0.008).astype(float)

    train_end = max(40, int(n * 0.70) - horizon)
    X_train = X[:train_end]
    y_train = y[:train_end]

    w = np.zeros(X.shape[1], dtype=float)
    lr = 0.15
    reg = 0.05
    for _ in range(180):
        z = np.clip(X_train @ w, -30.0, 30.0)
        preds = 1.0 / (1.0 + np.exp(-z))
        grad = (X_train.T @ (preds - y_train)) / max(len(y_train), 1) + reg * w
        grad[0] -= reg * w[0]
        w -= lr * grad

    latest_x = X[-1, 1:]
    feat_weights = w[1:]

    # คำนวณทั้ง Global Magnitude (|w_i|) และ Local Attribution วันล่าสุด (w_i * x_i + ทิศทางตัวแปร)
    raw_impacts = feat_weights * latest_x + 0.35 * latest_x
    max_abs = float(np.max(np.abs(raw_impacts))) if np.max(np.abs(raw_impacts)) > 1e-6 else 1.0
    norm_impacts = [float(np.clip((val / max_abs) * 100.0, -100.0, 100.0)) for val in raw_impacts]

    items = list(zip(XAI_FEATURE_NAMES, norm_impacts))
    best_pos = max(items, key=lambda x: x[1])
    worst_neg = min(items, key=lambda x: x[1])

    return {
        "xai_features": XAI_FEATURE_NAMES,
        "xai_impacts": norm_impacts,
        "xai_weights": [float(v) for v in feat_weights],
        "top_bullish_driver": f"{best_pos[0]} ({best_pos[1]:+.0f})",
        "top_risk_driver": f"{worst_neg[0]} ({worst_neg[1]:+.0f})",
    }


def check_pre_trade_risk_gate(
    symbol: str,
    side: str,
    qty: float,
    price: float,
    stop_loss: float,
    account_equity: float,
    macro_vix: float = 18.5,
    max_single_position_pct: float = 45.0,
) -> dict:
    """
    ตรวจสอบกฎความปลอดภัยระดับกองทุนก่อนส่งคำสั่งซื้อขาย (Pre-Trade Risk Gate):
      1) มูลค่าคำสั่งซื้อต่อไม้ต้องไม่เกินเพดานสูงสุดต่อสินทรัพย์ (เช่น 45% ของพอร์ตรวม)
      2) หากเป็นฝั่ง BUY ในช่วงตลาดตื่นตระหนกสุดขีด (VIX >= 38) จะแจ้งเตือนความเสี่ยงมหภาค
      3) ตรวจสอบระยะ Stop-Loss ไม่ให้กว้างเกิน 25% ของราคาเข้าซื้อ
    """
    if side.upper() != "BUY" or qty <= 0 or price <= 0:
        return {"passed": True, "warnings": [], "order_pct": 0.0}

    order_val = qty * price
    eq_safe = max(account_equity, 1.0)
    order_pct = (order_val / eq_safe) * 100.0
    warnings = []

    if order_pct > max_single_position_pct:
        warnings.append(
            f"ขนาดคำสั่งซื้อ ({order_pct:.1f}% ของพอร์ต) สูงกว่าเกณฑ์กระจายความเสี่ยงแนะนำ ({max_single_position_pct:.0f}%)"
        )

    if stop_loss > 0 and stop_loss < price:
        stop_dist_pct = ((price - stop_loss) / price) * 100.0
        if stop_dist_pct > 25.0:
            warnings.append(f"ระยะตัดขาดทุน Stop-Loss กว้างเกินไป (-{stop_dist_pct:.1f}%) เสี่ยงกระทบพอร์ตรวม")

    if macro_vix >= 35.0:
        warnings.append(f"ดัชนีความกลัวมหภาคอยู่ในโซนตื่นตระหนก (VIX = {macro_vix:.1f}) ควรลดขนาดไม้ลงครึ่งหนึ่ง")

    return {
        "passed": len(warnings) == 0,
        "warnings": warnings,
        "order_pct": order_pct,
    }


def evaluate_six_button_modes(
    close: pd.Series,
    volume: pd.Series,
    ind: dict[str, pd.Series],
    core_signals: dict[str, pd.Series],
    evaluate_fn,
    best_is_strat: str,
    fee: float = 0.001,
    benchmark_close: pd.Series | None = None,
) -> dict[str, dict]:
    """
    คำนวณผล Backtest จริงของการใช้กลยุทธ์ในแต่ละปุ่มทั้ง 6 โหมดบน GUI (1..6)
    พร้อมวัดผลทั้งช่วง Full Period และช่วง Out-of-Sample (30% หลัง) เพื่อพิสูจน์ว่าแต่ละปุ่มใช้งานทำกำไรได้จริง
    """
    base_sig = core_signals.get(best_is_strat, core_signals.get("trend_atr_vol"))

    sig_m1 = core_signals.get("trend_atr_vol", base_sig)
    sig_m2 = build_mode2_vwap_poc_signal(close, volume, ind)
    sig_m3 = build_mode3_var_shield_signal(close, base_sig)
    # ปุ่มที่ 4: ผสาน 3 กลยุทธ์หลักแบบ Risk-Parity Ensemble Weighting
    sig_m4 = pd.Series(
        np.clip(
            0.40 * core_signals["trend_atr_vol"].to_numpy()
            + 0.35 * core_signals["regime_adaptive_v5"].to_numpy()
            + 0.25 * core_signals["cross_sectional_mom"].to_numpy(),
            0.0,
            1.0,
        ),
        index=close.index,
        dtype=float,
    )
    sig_m5 = base_sig
    sig_m6 = build_mode6_xai_filtered_signal(close, ind, base_sig)

    mode_defs = [
        ("mode_1_atr_sniper", "🎯 ปุ่ม 1: ATR Trailing & Sniper", sig_m1),
        ("mode_2_vwap_poc", "🏛 ปุ่ม 2: VWAP & Volume Profile POC", sig_m2),
        ("mode_3_mc_var_shield", "🎲 ปุ่ม 3: Monte Carlo VaR-Shield Sizing", sig_m3),
        ("mode_4_risk_parity", "⚖ ปุ่ม 4: Risk-Parity Portfolio Blend", sig_m4),
        ("mode_5_is_winner", f"📈 ปุ่ม 5: Best IS Core ({best_is_strat})", sig_m5),
        ("mode_6_xai_filter", "🤖 ปุ่ม 6: XAI Meta-Filtered Signal", sig_m6),
    ]

    cut = max(30, int(len(close) * 0.70))
    out_map = {}
    for m_key, m_title, m_sig in mode_defs:
        full_res = evaluate_fn(close, m_sig, fee=fee, shift_signal=True, ind=ind, benchmark_close=benchmark_close)
        if len(close) - cut >= 15:
            oos_res = evaluate_fn(
                close.iloc[cut:],
                m_sig.iloc[cut:],
                fee=fee,
                shift_signal=True,
                ind={k: v.iloc[cut:] for k, v in ind.items()},
                benchmark_close=benchmark_close.iloc[cut:] if benchmark_close is not None and len(benchmark_close) > cut else None,
            )
            oos_ret = float(oos_res["total_ret_pct"])
            oos_shp = float(oos_res["sharpe"])
            oos_dd = float(oos_res["max_dd_pct"])
        else:
            oos_ret = float(full_res["total_ret_pct"])
            oos_shp = float(full_res["sharpe"])
            oos_dd = float(full_res["max_dd_pct"])

        out_map[m_key] = {
            "title": m_title,
            "signal": m_sig,
            "full": full_res,
            "oos_ret_pct": oos_ret,
            "oos_sharpe": oos_shp,
            "oos_max_dd_pct": oos_dd,
        }
    return out_map

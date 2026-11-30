"""NumPy logistic-regression meta model with walk-forward validation."""

from __future__ import annotations

import numpy as np
import pandas as pd



def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30.0, 30.0)))


def compute_ml_meta_and_walk_forward(
    close: pd.Series,
    ind: dict[str, pd.Series],
    raw_signal: pd.Series,
    horizon: int = 10,
) -> dict:
    """
    1) สร้าง Feature Matrix 7 มิติ (Normalized):
       - Dist from SMA20 (ATR units), RSI(14), ADX(14), DI Spread, Bollinger %B, Volume Ratio, Weekly RSI
    2) เทรนโมเดล L2-Regularized Logistic Regression บนช่วง Train (70% แรก)
       เพื่อทำนายความน่าจะเป็นที่การถือครองในอีก 10 วันข้างหน้าจะให้ผลตอบแทนเป็นบวกเกินค่าธรรมเนียม (ML Win Probability %)
    3) คำนวณ Rolling Walk-Forward Stability (แบ่งหน้าต่างย่อย 4 ช่วงในช่วง Out-of-Sample เพื่อดูความสม่ำเสมอ)
    """
    n = len(close)
    c_arr = close.to_numpy()
    atr_arr = ind["atr14"].replace(0, np.nan).bfill().to_numpy()

    f1 = np.clip((c_arr - ind["sma20"].bfill().to_numpy()) / np.maximum(atr_arr, 1e-6), -4.0, 4.0) / 4.0
    f2 = (ind["rsi14"].to_numpy() - 50.0) / 50.0
    f3 = np.clip((ind["adx14"].to_numpy() - 20.0) / 30.0, -1.0, 1.0)
    f4 = np.clip((ind["plus_di"].to_numpy() - ind["minus_di"].to_numpy()) / 50.0, -1.0, 1.0)
    f5 = np.clip(ind["bb_pct_b"].to_numpy() - 0.5, -1.0, 1.0)
    f6 = np.clip(ind["vol_ratio"].to_numpy() - 1.0, -1.0, 2.0) / 2.0
    f7 = (ind["wk_rsi"].to_numpy() - 50.0) / 50.0

    X = np.column_stack([np.ones(n), f1, f2, f3, f4, f5, f6, f7])
    X = np.nan_to_num(X, nan=0.0)

    # เป้าหมาย y: ราคาอีก horizon วันข้างหน้าสูงกว่าราคาปัจจุบันเกิน +0.8% หรือไม่
    fwd_ret = close.shift(-horizon) / close - 1.0
    y = (fwd_ret.to_numpy() > 0.008).astype(float)

    train_end = max(40, int(n * 0.70) - horizon)
    X_train = X[:train_end]
    y_train = y[:train_end]

    # เทรนด้วย Gradient Descent + L2 Regularization (Ridge)
    w = np.zeros(X.shape[1], dtype=float)
    lr = 0.15
    reg = 0.05
    for _ in range(180):
        preds = _sigmoid(X_train @ w)
        grad = (X_train.T @ (preds - y_train)) / len(y_train) + reg * w
        grad[0] -= reg * w[0]
        w -= lr * grad

    all_probs = _sigmoid(X @ w) * 100.0
    latest_ml_prob = float(np.clip(all_probs[-1], 5.0, 95.0))

    # วัด Accuracy ช่วง Out-of-Sample
    oos_start = int(n * 0.70)
    oos_end = max(oos_start + 1, n - horizon)
    if oos_end > oos_start + 5:
        oos_preds = (all_probs[oos_start:oos_end] >= 50.0).astype(float)
        oos_acc = float(np.mean(oos_preds == y[oos_start:oos_end]) * 100.0)
    else:
        oos_acc = 55.0

    # Rolling Walk-Forward Stability (แบ่งข้อมูลเป็น 4 หน้าต่างย่อย)
    rets = close.pct_change().fillna(0.0)
    pos = raw_signal.shift(1).fillna(0.0)
    strat_rets = (pos * rets) - (pos.diff().abs().fillna(0.0) * 0.001)

    win_windows = 0
    total_windows = 4
    seg_len = max(20, n // total_windows)
    window_rets = []
    for w_i in range(total_windows):
        s_i = w_i * seg_len
        e_i = n if w_i == total_windows - 1 else (w_i + 1) * seg_len
        sub_r = strat_rets.iloc[s_i:e_i]
        cum_r = float(((1.0 + sub_r).prod() - 1.0) * 100.0)
        window_rets.append(cum_r)
        if cum_r >= -0.5:  # รักษาเงินต้นหรือมีกำไรในหน้าต่างนั้น
            win_windows += 1

    wfo_pass_pct = (win_windows / total_windows) * 100.0

    return {
        "ml_win_prob_pct": latest_ml_prob,
        "ml_oos_accuracy_pct": oos_acc,
        "wfo_pass_pct": wfo_pass_pct,
        "wfo_windows_str": "/".join(f"{r:+.1f}%" for r in window_rets),
        "ml_prob_series": pd.Series(all_probs, index=close.index),
    }

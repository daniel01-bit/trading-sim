"""Rolling walk-forward gate (252-day train, 63-day test)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from trading_sim.quant.constants import RISK_FREE_RATE
from trading_sim.quant.performance import compute_dynamic_slippage_series
from trading_sim.quant.universe import _check_go_no_go_gate


def run_rolling_walk_forward_gate(
    close: pd.Series,
    ind: dict[str, pd.Series],
    core_signals: dict[str, pd.Series],
    evaluate_fn,
    train_days: int = 252,
    test_days: int = 63,
    fee: float = 0.001,
    benchmark_close: pd.Series | None = None,
) -> dict:
    """
    Rolling Walk-Forward Optimization & Go/No-Go Validation Gate (12M Train -> 3M OOS -> Roll Forward):
      - ในแต่ละ Fold: เลือกกลยุทธ์ที่ชนะ (จาก 3 แกนหลัก Active) เฉพาะบนช่วง Train (252 วัน) เท่านั้น
      - ล็อกผู้ชนะนั้นแล้วนำไปรันวัดผลจริงบนช่วง Test ที่ไม่เคยเห็นมาก่อน (63 วันถัดไป) รวม Commission + Dynamic Slippage
      - เย็บผลตอบแทนทุก OOS Fold ต่อเนื่องเป็น Stitched OOS Equity Curve แล้วตรวจผ่านเกณฑ์ Go/No-Go Gate:
        (OOS Sharpe > 1.2, Profit Factor > 1.35, Max Drawdown < 15%)
    """
    n = len(close)
    candidates = [k for k in core_signals.keys() if k != "buy_hold"]
    if not candidates:
        candidates = list(core_signals.keys())

    # ปรับขนาดหน้าต่างอัตโนมัติหากข้อมูลสั้นกว่า 15 เดือน แต่ยังคงโครงสร้าง Rolling OOS เหมือนเดิม
    eff_train = min(train_days, max(80, int(n * 0.50)))
    eff_test = min(test_days, max(21, int((n - eff_train) / 3))) if n > eff_train + 30 else max(15, n - eff_train)

    stitched_rets_parts = []
    fold_details = []
    pos_start = eff_train

    while pos_start + 10 <= n:
        tr_start = max(0, pos_start - eff_train)
        tr_end = pos_start
        te_start = pos_start
        te_end = min(n, pos_start + eff_test)

        c_tr = close.iloc[tr_start:tr_end]
        ind_tr = {k: v.iloc[tr_start:tr_end] for k, v in ind.items()}

        # เลือกผู้ชนะเฉพาะบนหน้าต่าง Train เท่านั้น (Zero Selection Bias)
        best_k = candidates[0]
        best_score = -1e9
        for k in candidates:
            r_tr = evaluate_fn(c_tr, core_signals[k].iloc[tr_start:tr_end], fee=fee, shift_signal=True, ind=ind_tr)
            sc = r_tr["sharpe"] + 0.30 * r_tr["calmar"]
            if sc > best_score:
                best_score = sc
                best_k = k

        # รันวัดผล Out-of-Sample บนช่วง Test ที่ไม่เคยเห็นมาก่อน (Shift 1 Bar + Dynamic Slippage)
        c_te = close.iloc[te_start:te_end]
        ind_te = {k: v.iloc[te_start:te_end] for k, v in ind.items()}
        sig_te = core_signals[best_k].iloc[te_start:te_end].clip(0.0, 1.0)
        rets_te = c_te.pct_change().fillna(0.0)
        pos_te = sig_te.shift(1).fillna(float(core_signals[best_k].iloc[te_start - 1]) if te_start > 0 else 0.0)
        trades_te = pos_te.diff().abs().fillna(0.0)
        slip_te = compute_dynamic_slippage_series(c_te, ind_te)
        net_te = (pos_te * rets_te) - (trades_te * (fee + slip_te))

        stitched_rets_parts.append(net_te)
        fold_ret_pct = float(((1.0 + net_te).prod() - 1.0) * 100.0)
        fold_details.append({
            "fold": len(fold_details) + 1,
            "train_range": f"{close.index[tr_start].strftime('%Y-%m-%d')}..{close.index[tr_end - 1].strftime('%Y-%m-%d')}",
            "test_range": f"{c_te.index[0].strftime('%Y-%m-%d')}..{c_te.index[-1].strftime('%Y-%m-%d')}",
            "locked_strategy": best_k,
            "oos_ret_pct": fold_ret_pct,
        })
        pos_start += eff_test

    if not stitched_rets_parts:
        raise ValueError("ข้อมูลสั้นเกินไปสำหรับการรัน Rolling Walk-Forward Validation")

    stitched_rets = pd.concat(stitched_rets_parts)
    stitched_eq = (1.0 + stitched_rets).cumprod() * 100.0
    oos_total_ret = float((stitched_eq.iloc[-1] / 100.0 - 1.0) * 100.0)
    oos_days = max(len(stitched_rets), 1)
    oos_cagr = float(((stitched_eq.iloc[-1] / 100.0) ** (252.0 / oos_days) - 1.0) * 100.0) if stitched_eq.iloc[-1] > 0 else -100.0

    ann_r = float(stitched_rets.mean() * 252.0)
    ann_v = float(stitched_rets.std() * np.sqrt(252.0))
    oos_sharpe = float((ann_r - RISK_FREE_RATE) / ann_v) if ann_v > 1e-9 else 0.0

    down = stitched_rets[stitched_rets < 0]
    down_v = float(down.std() * np.sqrt(252.0)) if len(down) > 1 else 0.0
    oos_sortino = float((ann_r - RISK_FREE_RATE) / down_v) if down_v > 1e-9 else 0.0

    dd = (stitched_eq - stitched_eq.cummax()) / stitched_eq.cummax() * 100.0
    oos_max_dd = float(dd.min())

    # คำนวณ Profit Factor ของช่วง OOS (ราย Fold หรือรายวัน)
    pos_r = stitched_rets[stitched_rets > 0].sum()
    neg_r = abs(stitched_rets[stitched_rets < 0].sum())
    oos_pf = float(pos_r / neg_r) if neg_r > 1e-9 else (99.99 if pos_r > 0 else 0.0)

    gate = _check_go_no_go_gate(oos_sharpe, oos_pf, oos_max_dd)
    return {
        "n_folds": len(fold_details),
        "train_days": eff_train,
        "test_days": eff_test,
        "oos_days": oos_days,
        "oos_total_ret_pct": oos_total_ret,
        "oos_cagr_pct": oos_cagr,
        "oos_sharpe": oos_sharpe,
        "oos_sortino": oos_sortino,
        "oos_profit_factor": oos_pf,
        "oos_max_dd_pct": oos_max_dd,
        "fold_details": fold_details,
        "stitched_equity": stitched_eq,
        **gate,
    }

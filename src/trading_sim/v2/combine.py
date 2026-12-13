"""Calibration and the log-odds combiner (combined_v2).

Fixed 2026-12-13 (docs/v2-design.md s.6), do not tune:
- Calibration per source: Platt scaling, p_cal = sigmoid(a + b * logit(p)), fitted on that
  source's scored outcomes (label: realized_return > 0) up to the 1st session of the month.
  Used only once a source has >= MIN_CALIB scored signals; before that p_cal = p.
- Weights, refreshed monthly from the same data: w_s proportional to max(0, BSS_s), where
  BSS_s = 1 - Brier_s / Brier(always_up) over the last WEIGHT_WINDOW_DAYS of scored signals,
  needing >= MIN_CALIB scored. If no source qualifies: equal weights.
- Each available source's weight is capped at MAX_WEIGHT. Whatever weight is left goes to a
  0.5 prior, so one source alone gives logit(p) * 0.7, never full confidence.
- Sources that abstain (news_event meta.abstain) are left out for that ticker-day.
- combined = sigmoid(sum_s w_s * logit(p_cal_s)).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from trading_sim.signals.schema import Signal, Source

INPUTS = (Source.QUANT_5D, Source.NEWS_EVENT, Source.COUNCIL, Source.EARNINGS_DRIFT)
MIN_CALIB = 300
MAX_WEIGHT = 0.70
WEIGHT_WINDOW_DAYS = 180
EPS = 1e-4


def logit(p):
    p = np.clip(np.asarray(p, dtype=float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.asarray(x, dtype=float)))


@dataclass(frozen=True)
class Platt:
    a: float = 0.0
    b: float = 1.0
    n: int = 0

    def __call__(self, p: float) -> float:
        return float(sigmoid(self.a + self.b * logit(p)))


def fit_platt(prob: np.ndarray, y: np.ndarray, l2: float = 1.0, iters: int = 50) -> Platt:
    x = logit(prob)
    A = np.column_stack([np.ones(len(x)), x])
    w = np.array([0.0, 1.0])
    prior = np.array([0.0, 1.0])  # shrink toward "already calibrated"
    for _ in range(iters):
        p = sigmoid(A @ w)
        g = A.T @ (p - y) + l2 * (w - prior)
        H = (A * (p * (1 - p))[:, None]).T @ A + l2 * np.eye(2)
        step = np.linalg.solve(H, g)
        w -= step
        if np.max(np.abs(step)) < 1e-9:
            break
    return Platt(float(w[0]), float(w[1]), int(len(y)))


def month_start(d: date) -> date:
    return date(d.year, d.month, 1)


@dataclass
class CombinerState:
    as_of_month: date
    calib: dict[str, Platt]
    weights: dict[str, float]          # raw (pre-cap) weights, sum 1 over sources
    bss: dict[str, float]

    def as_meta(self) -> dict:
        return {"month": str(self.as_of_month), "weights": {k: round(v, 4) for k, v in self.weights.items()},
                "bss": {k: round(v, 4) for k, v in self.bss.items()},
                "calibrated": {k: [round(c.a, 4), round(c.b, 4), c.n] for k, c in self.calib.items()}}


def fit_state(outcomes: pd.DataFrame, as_of: date) -> CombinerState:
    """`outcomes` as from Ledger.list_outcomes(); only rows with as_of before the month's start
    and (for safety) scored before it are used."""
    m0 = month_start(as_of)
    calib, bss = {}, {}
    if not outcomes.empty:
        o = outcomes[pd.to_datetime(outcomes["as_of"]).dt.date < m0]
        if "scored_at" in o:
            o = o[pd.to_datetime(o["scored_at"]).dt.date < m0]
        ref = o[o["source"] == Source.ALWAYS_UP.value]
        for src in INPUTS:
            g = o[o["source"] == src.value]
            if src is Source.NEWS_EVENT:  # abstentions are recorded at exactly 0.5
                g = g[g["prob_up"] != 0.5]
            if len(g) >= MIN_CALIB:
                calib[src.value] = fit_platt(g["prob_up"].to_numpy(), (g["realized_return"] > 0).to_numpy(float))
                lo = pd.Timestamp(m0) - pd.Timedelta(days=WEIGHT_WINDOW_DAYS)
                recent = g[pd.to_datetime(g["as_of"]) >= lo]
                rref = ref[pd.to_datetime(ref["as_of"]) >= lo]
                if len(recent) >= MIN_CALIB and len(rref):
                    bss[src.value] = 1.0 - recent["brier"].mean() / rref["brier"].mean()
    pos = {k: max(0.0, v) for k, v in bss.items()}
    tot = sum(pos.values())
    if tot > 0:
        weights = {k: v / tot for k, v in pos.items()}
    else:
        weights = {s.value: 1.0 / len(INPUTS) for s in INPUTS}
    return CombinerState(m0, calib, weights, bss)


def cap_weights(w: dict[str, float], cap: float = MAX_WEIGHT) -> dict[str, float]:
    """Renormalize the available sources' weights to 1, then cap each at `cap`, handing the
    excess to the others (water-filling). If all are capped, the rest goes to the 0.5 prior."""
    if not w:
        return {}
    tot = sum(w.values())
    w = {k: (v / tot if tot > 0 else 1.0 / len(w)) for k, v in w.items()}
    fixed: dict[str, float] = {}
    for _ in range(len(w)):
        free = {k: v for k, v in w.items() if k not in fixed}
        left = 1.0 - sum(fixed.values())
        ftot = sum(free.values())
        scaled = {k: (v / ftot * left if ftot > 0 else left / len(free)) for k, v in free.items()}
        over = {k for k, v in scaled.items() if v > cap}
        if not over:
            return {**fixed, **scaled}
        for k in over:
            fixed[k] = cap
    return fixed


def combine_v2(signals: list[Signal], state: CombinerState) -> Signal | None:
    """Combine one ticker-day's input signals. None if there is no usable input."""
    usable = [s for s in signals if s.source in INPUTS and not s.meta.get("abstain")]
    if not usable:
        return None
    t, d = usable[0].ticker, usable[0].as_of
    if any(s.ticker != t or s.as_of != d for s in usable):
        raise ValueError("combine_v2 needs one ticker and date")
    raw = {s.source.value: state.weights.get(s.source.value, 0.0) for s in usable}
    if sum(raw.values()) <= 0:
        raw = {k: 1.0 for k in raw}
    w = cap_weights(raw)
    parts, x = {}, 0.0
    for s in usable:
        k = s.source.value
        pc = state.calib[k](s.prob_up) if k in state.calib else s.prob_up
        x += w[k] * float(logit(pc))
        parts[k] = {"prob": s.prob_up, "prob_cal": round(pc, 4), "weight": round(w[k], 4)}
    p = float(sigmoid(x))
    return Signal(ticker=t, as_of=d, source=Source.COMBINED_V2, prob_up=round(p, 4),
                  confidence=round(min(1.0, abs(p - 0.5) * 4), 4), horizon_days=5,
                  meta={"inputs": parts, "prior_weight": round(1 - sum(w.values()), 4), "state": state.as_meta()})


def calibration_table(outcomes: pd.DataFrame, source: str, bins: int = 10) -> pd.DataFrame:
    """Reliability table for a calibration plot: per prob bin, mean forecast vs share up."""
    g = outcomes[outcomes["source"] == source]
    if g.empty:
        return pd.DataFrame(columns=["bin_lo", "bin_hi", "n", "mean_prob", "frac_up"])
    edges = np.linspace(0, 1, bins + 1)
    cut = pd.cut(g["prob_up"], edges, include_lowest=True)
    t = g.groupby(cut, observed=True).agg(n=("prob_up", "size"), mean_prob=("prob_up", "mean"),
                                          frac_up=("realized_return", lambda r: float((r > 0).mean())))
    t["bin_lo"] = [iv.left for iv in t.index]
    t["bin_hi"] = [iv.right for iv in t.index]
    return t.reset_index(drop=True)[["bin_lo", "bin_hi", "n", "mean_prob", "frac_up"]]

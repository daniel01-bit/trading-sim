"""Pre-registered combiner: a fixed-weight average of council and quant probabilities.

The weight is fixed BEFORE any forward results exist and must not be tuned on the
forward ledger; otherwise the combined score is no longer an honest out-of-sample test.
"""

from __future__ import annotations

from trading_sim.signals.schema import Signal, Source

COUNCIL_WEIGHT = 0.5  # pre-registered 2026-12-01; do not tune on forward results


def combine(council: Signal, quant: Signal, council_weight: float = COUNCIL_WEIGHT) -> Signal:
    if council.ticker != quant.ticker or council.as_of != quant.as_of:
        raise ValueError("can only combine signals for the same ticker and date")
    if council.horizon_days != quant.horizon_days:
        raise ValueError("can only combine signals with the same horizon")
    if not 0.0 <= council_weight <= 1.0:
        raise ValueError("council_weight must be within [0, 1]")
    w = council_weight
    return Signal(
        ticker=council.ticker,
        as_of=council.as_of,
        source=Source.COMBINED,
        prob_up=w * council.prob_up + (1 - w) * quant.prob_up,
        confidence=w * council.confidence + (1 - w) * quant.confidence,
        horizon_days=council.horizon_days,
        meta={"council_weight": w, "council_prob": council.prob_up, "quant_prob": quant.prob_up},
    )

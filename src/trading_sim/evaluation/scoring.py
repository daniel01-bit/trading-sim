"""Score one signal against what actually happened over its horizon.

Entry rule (fixed 2026-12-01, before any signal was scored): a signal made after the close
of `as_of` can only be traded at the next session's open. The primary return is therefore
open(as_of + 1) -> close(as_of + horizon). The close(as_of) -> close(as_of + horizon) return
is kept as a secondary number, because it would credit after-hours moves nobody could trade.
"""

from __future__ import annotations

from dataclasses import dataclass

from trading_sim.signals.schema import Direction, Signal

ROUND_TRIP_COST = 0.001  # 0.1% commission, matching both legacy projects


@dataclass(frozen=True)
class Outcome:
    realized_return: float  # ticker return, next open -> horizon close (tradable), e.g. 0.012 = +1.2%
    spy_return: float       # SPY over the same window
    up: bool                # realized_return > 0
    brier: float            # (prob_up - up)^2; 0.25 = coin flip
    hit: bool | None        # direction right? None for FLAT signals
    excess_return: float    # after cost, vs the same-direction SPY position: UP = long stock - long SPY,
                            # DOWN = short stock - short SPY; 0 for FLAT (bug fix 2026-12-13, see below)
    beat_spy: bool | None = None          # realized_return > spy_return
    brier_vs_spy: float | None = None     # (prob_up - beat_spy)^2, prob_up read as P(beat SPY)
    hit_vs_spy: bool | None = None        # UP and beat SPY, or DOWN and lagged SPY; None for FLAT
    cc_return: float | None = None        # secondary: close(as_of) -> horizon close
    spy_cc_return: float | None = None
    excess_return_v1: float | None = None  # the pre-2026-12-13 value (strategy - long SPY), kept for audit


def _excess(direction: Direction | None, strat: float, spy_return: float) -> float:
    """Strategy return minus a benchmark that takes the same side in SPY.

    Bug fix 2026-12-13 (not a rule change): until then DOWN signals were also compared with
    long SPY, so in a falling market a short got SPY's fall credited twice. The benchmark for
    a short is short SPY: excess = (-r - cost) - (-spy_return)."""
    if direction is Direction.UP:
        return strat - spy_return
    if direction is Direction.DOWN:
        return strat + spy_return
    return 0.0


def score(
    signal: Signal,
    realized_return: float,
    spy_return: float,
    *,
    cc_return: float | None = None,
    spy_cc_return: float | None = None,
) -> Outcome:
    up = realized_return > 0.0
    beat = realized_return > spy_return
    brier = (signal.prob_up - (1.0 if up else 0.0)) ** 2
    if signal.direction is Direction.UP:
        hit: bool | None = up
        hit_rel: bool | None = beat
        strat = realized_return - ROUND_TRIP_COST
    elif signal.direction is Direction.DOWN:
        hit = not up
        hit_rel = not beat
        strat = -realized_return - ROUND_TRIP_COST
    else:
        hit = hit_rel = None
        strat = 0.0
    return Outcome(
        realized_return=realized_return,
        spy_return=spy_return,
        up=up,
        brier=brier,
        hit=hit,
        excess_return=_excess(signal.direction, strat, spy_return),
        excess_return_v1=strat - spy_return if hit is not None else 0.0,
        beat_spy=beat,
        brier_vs_spy=(signal.prob_up - (1.0 if beat else 0.0)) ** 2,
        hit_vs_spy=hit_rel,
        cc_return=cc_return,
        spy_cc_return=spy_cc_return,
    )

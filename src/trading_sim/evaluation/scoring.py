"""Score one signal against what actually happened over its horizon."""

from __future__ import annotations

from dataclasses import dataclass

from trading_sim.signals.schema import Direction, Signal

ROUND_TRIP_COST = 0.001  # 0.1% commission, matching both legacy projects


@dataclass(frozen=True)
class Outcome:
    realized_return: float  # ticker return over the horizon, e.g. 0.012 = +1.2%
    spy_return: float
    up: bool                # did the ticker close above its as_of close?
    brier: float            # (prob_up - up)^2; 0.25 = coin flip
    hit: bool | None        # direction right? None for FLAT signals
    excess_return: float    # long-if-UP / short-if-DOWN / flat return minus SPY, after cost


def score(signal: Signal, realized_return: float, spy_return: float) -> Outcome:
    up = realized_return > 0.0
    brier = (signal.prob_up - (1.0 if up else 0.0)) ** 2
    if signal.direction is Direction.UP:
        hit: bool | None = up
        strat = realized_return - ROUND_TRIP_COST
    elif signal.direction is Direction.DOWN:
        hit = not up
        strat = -realized_return - ROUND_TRIP_COST
    else:
        hit = None
        strat = 0.0
    return Outcome(
        realized_return=realized_return,
        spy_return=spy_return,
        up=up,
        brier=brier,
        hit=hit,
        excess_return=strat - spy_return if hit is not None else 0.0,
    )

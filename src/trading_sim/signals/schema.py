"""The one signal format every source emits.

The ledger and the evaluator only see `Signal`, so they never need to know whether
a signal came from the news council, the quant strategies, or the combiner.
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Source(str, Enum):
    COUNCIL = "council"
    QUANT = "quant"
    COMBINED = "combined"
    # baselines: a source must beat these, not only the 0.25 coin-flip Brier, to count as an edge
    RANDOM = "random"
    ALWAYS_UP = "always_up"
    # candidates from docs/strategies-tried.md (added 2026-12-01)
    REVERSAL = "reversal"
    NEWS_SPLIT = "news_split"
    # v2 sources, added 2026-12-13 beside the ones above (docs/v2-design.md)
    QUANT_5D = "quant_5d"
    FOLLOW_SPY = "follow_spy"          # baseline: the same SPY-timing prob for every ticker
    EARNINGS_DRIFT = "earnings_drift"
    NEWS_EVENT = "news_event"
    COMBINED_V2 = "combined_v2"


class Direction(str, Enum):
    UP = "up"
    DOWN = "down"
    FLAT = "flat"


# A probability inside this band around 0.5 is reported as FLAT.
FLAT_BAND = 0.05


def direction_from_prob(prob_up: float, band: float = FLAT_BAND) -> Direction:
    if prob_up >= 0.5 + band:
        return Direction.UP
    if prob_up <= 0.5 - band:
        return Direction.DOWN
    return Direction.FLAT


class Signal(BaseModel):
    """A forecast for one ticker, made with data available up to `as_of` (market close)."""

    model_config = ConfigDict(frozen=True)

    ticker: str
    as_of: date
    source: Source
    prob_up: float = Field(ge=0.0, le=1.0, description="P(ticker beats 0% return over the horizon)")
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    horizon_days: int = Field(default=5, ge=1, le=60)
    direction: Direction | None = None
    meta: dict[str, Any] = Field(default_factory=dict)

    @field_validator("ticker")
    @classmethod
    def _norm_ticker(cls, v: str) -> str:
        v = v.strip().upper()
        if not v:
            raise ValueError("ticker must not be empty")
        return v

    @model_validator(mode="after")
    def _fill_direction(self) -> "Signal":
        if self.direction is None:
            object.__setattr__(self, "direction", direction_from_prob(self.prob_up))
        return self

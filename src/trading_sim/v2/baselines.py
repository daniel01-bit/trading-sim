"""follow_spy: a baseline that only times the market.

Every ticker gets the same prob on a date, taken from SPY's own last 5 days:
    z = SPY 5-day return / (stdev of SPY daily returns over 60 sessions * sqrt(5))
    prob_up = 0.55 + 0.10 * clip(z, -2, 2) / 2      (range [0.45, 0.65])
0.55 is the always_up base rate. A source whose edge disappears next to follow_spy was mostly
forecasting the market, not the stock. Fixed 2026-12-13; do not tune.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from trading_sim.signals.schema import Signal, Source

BASE = 0.55
SPAN = 0.10
Z_CAP = 2.0


def follow_spy_prob(spy_close: pd.Series, as_of: date) -> float:
    s = spy_close.dropna()
    idx = pd.to_datetime(s.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    s = s[s.index <= pd.Timestamp(as_of)]
    if len(s) < 66 or s.index[-1] != pd.Timestamp(as_of):
        raise ValueError(f"no SPY history for {as_of}")
    sd = float(s.pct_change().iloc[-60:].std())
    z = float(s.iloc[-1] / s.iloc[-6] - 1.0) / (sd * np.sqrt(5)) if sd > 0 else 0.0
    return round(BASE + SPAN * float(np.clip(z, -Z_CAP, Z_CAP)) / Z_CAP, 4)


def follow_spy_series(spy_close: pd.Series) -> pd.Series:
    """Vectorized version for the backtest (same formula, every date)."""
    s = spy_close.dropna()
    sd = s.pct_change().rolling(60, min_periods=60).std()
    z = (s / s.shift(5) - 1.0) / (sd * np.sqrt(5))
    return (BASE + SPAN * z.clip(-Z_CAP, Z_CAP) / Z_CAP).round(4)


def follow_spy_signal(ticker: str, as_of: date, prob: float) -> Signal:
    return Signal(ticker=ticker, as_of=as_of, source=Source.FOLLOW_SPY, prob_up=prob,
                  horizon_days=5, meta={"rule": "spy_5d_z"})

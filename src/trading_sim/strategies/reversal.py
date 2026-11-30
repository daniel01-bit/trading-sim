"""Short-term reversal, and the same rule split by whether the move came with news.

Both read the as_of day's move relative to SPY, scaled by its own recent volatility:

    z = (r_ticker - r_spy) on as_of / stdev of that daily difference over the prior 60 sessions

- `reversal` (price only, the control): fade the move. prob_up = 0.5 - 0.125 * clip(z, -2, 2)
- `news_split`: same as `reversal` when no headline came out in the window; when one did,
  follow the move instead: prob_up = 0.5 + 0.125 * clip(z, -2, 2).

So the two differ only on news days, and comparing them is a direct test of whether the news
split adds anything (Chan 2003; Boudoukh et al.). All constants fixed 2026-12-01, before any
result; do not tune them on forward results.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime

import numpy as np
import pandas as pd

from trading_sim.signals.schema import Signal, Source

VOL_WINDOW = 60
Z_CAP = 2.0
SPAN = 0.125  # prob_up range [0.25, 0.75], same as quant
HORIZON_DAYS = 5


def _daily(series: pd.Series, as_of: date) -> pd.Series:
    s = series.dropna().copy()
    idx = pd.to_datetime(s.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    return s[s.index <= pd.Timestamp(as_of)]


def move_zscore(close: pd.Series, spy_close: pd.Series, as_of: date) -> tuple[float, float]:
    """(z, relative return) of the as_of session. Raises if there is not enough history."""
    rel = (_daily(close, as_of).pct_change() - _daily(spy_close, as_of).pct_change()).dropna()
    if rel.empty or rel.index[-1] != pd.Timestamp(as_of):
        raise ValueError(f"no relative return for {as_of}")
    past = rel.iloc[-VOL_WINDOW - 1 : -1]
    if len(past) < VOL_WINDOW // 2:
        raise ValueError("not enough history for the volatility estimate")
    sd = float(past.std())
    if not np.isfinite(sd) or sd <= 0:
        raise ValueError("zero volatility")
    r = float(rel.iloc[-1])
    return r / sd, r


def _prob(z: float, sign: float) -> float:
    return round(0.5 + sign * SPAN * float(np.clip(z, -Z_CAP, Z_CAP)), 4)


def reversal_signal(ticker: str, as_of: date, close: pd.Series, spy_close: pd.Series) -> Signal:
    z, r = move_zscore(close, spy_close, as_of)
    return Signal(ticker=ticker, as_of=as_of, source=Source.REVERSAL, prob_up=_prob(z, -1.0),
                  confidence=min(1.0, abs(z) / Z_CAP), horizon_days=HORIZON_DAYS,
                  meta={"z": round(z, 3), "rel_return": round(r, 5)})


def news_split_signal(
    ticker: str,
    as_of: date,
    close: pd.Series,
    spy_close: pd.Series,
    news_times: Iterable[datetime],
    window: tuple[datetime, datetime],
) -> Signal:
    """`news_times` are the publish times (UTC, tz-aware) of the ticker's headlines; a headline
    counts when window[0] < time <= window[1]."""
    z, r = move_zscore(close, spy_close, as_of)
    lo, hi = window
    n_news = sum(1 for t in news_times if lo < t <= hi)
    return Signal(ticker=ticker, as_of=as_of, source=Source.NEWS_SPLIT,
                  prob_up=_prob(z, 1.0 if n_news else -1.0),
                  confidence=min(1.0, abs(z) / Z_CAP), horizon_days=HORIZON_DAYS,
                  meta={"z": round(z, 3), "rel_return": round(r, 5), "n_news": n_news,
                        "has_news": bool(n_news), "window": [lo.isoformat(), hi.isoformat()]})

"""earnings_drift: follow the earnings-reaction move (post-earnings focus, approved 2026-12-13).

Evidence: post-earnings drift has faded for large caps but is still reported in smaller
names, so this source is mainly a test on the mid-cap set.

Rule (fixed 2026-12-13, do not tune):
- Reaction window: an announcement before 09:30 New York time reacts that session; at or after
  16:00 the next session; any other or unknown time (yfinance often reports 00:00) uses two
  sessions, the announcement date and the next.
- z = (ticker return - SPY return) over the window / (stdev of the daily difference over the
  60 sessions before the window * sqrt(window length)).
- One signal at the close of the window's last session: prob_up = 0.5 + 0.125 * clip(z, -2, 2).
  No signal on any other day.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from trading_sim.signals.schema import Signal, Source

NEW_YORK = ZoneInfo("America/New_York")
SPAN = 0.125
Z_CAP = 2.0
VOL_WINDOW = 60
HORIZON_DAYS = 5


@dataclass(frozen=True)
class EarningsEvent:
    ticker: str
    when: datetime            # tz-aware if the time is known; naive midnight = unknown time
    eps_estimate: float | None = None
    eps_actual: float | None = None
    surprise_pct: float | None = None


def reaction_sessions(when: datetime, calendar: pd.DatetimeIndex) -> list[pd.Timestamp]:
    """The sessions (from `calendar`, normalized dates) whose returns form the reaction."""
    if when.tzinfo is not None:
        local = when.astimezone(NEW_YORK)
        d, t = pd.Timestamp(local.date()), local.time()
    else:
        d, t = pd.Timestamp(when.date()), time(0, 0)
    pos = int(calendar.searchsorted(d, side="left"))  # first session on/after the date
    if pos >= len(calendar):
        return []
    on_day = calendar[pos] == d
    if t != time(0, 0) and t < time(9, 30) and on_day:
        return [calendar[pos]]
    if t >= time(16, 0) and on_day:
        return [calendar[pos + 1]] if pos + 1 < len(calendar) else []
    if not on_day:  # announced on a non-trading day: the next session reacts
        return [calendar[pos]]
    return list(calendar[pos : pos + 2]) if pos + 1 < len(calendar) else []


def _norm(s: pd.Series) -> pd.Series:
    s = s.dropna().copy()
    idx = pd.to_datetime(s.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    return s[~s.index.duplicated(keep="last")].sort_index()


def reaction_z(close: pd.Series, spy_close: pd.Series, sessions: list[pd.Timestamp]) -> tuple[float, float]:
    c, s = _norm(close), _norm(spy_close)
    rel = (c.pct_change() - s.pct_change()).dropna()
    if not sessions or any(d not in rel.index for d in sessions):
        raise ValueError("reaction window not in price history")
    first = rel.index.get_loc(sessions[0])
    past = rel.iloc[max(0, first - VOL_WINDOW) : first]
    if len(past) < VOL_WINDOW // 2:
        raise ValueError("not enough history before the reaction")
    sd = float(past.std())
    if not np.isfinite(sd) or sd <= 0:
        raise ValueError("zero volatility")
    win = float(np.prod([1 + c.pct_change()[d] for d in sessions]) - np.prod([1 + s.pct_change()[d] for d in sessions]))
    return win / (sd * np.sqrt(len(sessions))), win


def earnings_drift_signal(event: EarningsEvent, close: pd.Series, spy_close: pd.Series,
                          calendar: pd.DatetimeIndex) -> Signal:
    sessions = reaction_sessions(event.when, calendar)
    z, rel = reaction_z(close, spy_close, sessions)
    as_of = sessions[-1].date()
    return Signal(
        ticker=event.ticker,
        as_of=as_of,
        source=Source.EARNINGS_DRIFT,
        prob_up=round(0.5 + SPAN * float(np.clip(z, -Z_CAP, Z_CAP)), 4),
        confidence=round(min(1.0, abs(z) / Z_CAP), 4),
        horizon_days=HORIZON_DAYS,
        meta={
            "z": round(z, 3), "rel_return": round(rel, 5), "window": [str(d.date()) for d in sessions],
            "announced": event.when.isoformat(), "surprise_pct": event.surprise_pct,
        },
    )


def signal_for(as_of: date, events: list[EarningsEvent], close: pd.Series, spy_close: pd.Series,
               calendar: pd.DatetimeIndex) -> Signal | None:
    """The earnings_drift signal dated `as_of`, if one of `events` has its reaction window
    ending on `as_of`; else None."""
    for ev in events:
        sess = reaction_sessions(ev.when, calendar)
        if sess and sess[-1].date() == as_of:
            return earnings_drift_signal(ev, close, spy_close, calendar)
    return None

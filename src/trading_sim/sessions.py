"""NYSE trading sessions and their close times (exchange_calendars "XNYS").

Two guards use this (bug fixes, docs/strategies-tried.md "Bug fixes", 2026-12-23):
- a bar counts only once its session's close is final (`final_bars`), so a run during market
  hours never scores on an unfinished bar; early closes (e.g. 24 Dec, 13:00 New York) come
  from the calendar, not from a fixed hour;
- a signal is scored only when every session from as_of to the exit day is in the data
  (`missing_sessions`), so a bar that Yahoo drops for a day cannot stretch a 5-session window.

If the calendar is not installed or a date is outside its range, weekdays stand in for
sessions and 16:00 New York for the close (holidays are then not known).
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import pandas as pd

log = logging.getLogger(__name__)
NEW_YORK = ZoneInfo("America/New_York")
# Yahoo's daily bar settles a little after the closing auction.
FINAL_DELAY = timedelta(minutes=15)


@lru_cache(maxsize=1)
def _calendar():
    try:
        import exchange_calendars as xc

        return xc.get_calendar("XNYS")
    except Exception as exc:  # pragma: no cover - depends on the install
        log.warning("exchange calendar unavailable (%s); using weekdays and 16:00 New York", exc)
        return None


def _in_range(cal, d: pd.Timestamp) -> bool:
    return cal is not None and cal.first_session <= d <= cal.last_session


def is_session(d: date) -> bool:
    ts = pd.Timestamp(d).normalize()
    cal = _calendar()
    if _in_range(cal, ts):
        return bool(cal.is_session(ts))
    return ts.weekday() < 5


def session_close(d: date) -> datetime:
    """The session's close as an aware UTC datetime (early closes included)."""
    ts = pd.Timestamp(d).normalize()
    cal = _calendar()
    if _in_range(cal, ts) and cal.is_session(ts):
        return cal.session_close(ts).to_pydatetime().astimezone(timezone.utc)
    return datetime.combine(ts.date(), time(16, 0), NEW_YORK).astimezone(timezone.utc)


def is_final(d: date, now: datetime) -> bool:
    """True once the bar for session `d` is final (its close plus FINAL_DELAY has passed)."""
    return now >= session_close(d) + FINAL_DELAY


def sessions_between(start: date, end: date) -> list[pd.Timestamp]:
    """Sessions from start to end, both included."""
    a, b = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
    if b < a:
        return []
    cal = _calendar()
    if _in_range(cal, a) and _in_range(cal, b):
        return list(cal.sessions_in_range(a, b))
    return [d for d in pd.bdate_range(a, b)]


def sessions_after(start: date, n: int) -> list[pd.Timestamp]:
    """`start` (if it is a session) followed by the next `n` sessions: as_of, t+1, ..., t+n."""
    a = pd.Timestamp(start).normalize()
    out = sessions_between(a, a + pd.Timedelta(days=max(10, n * 2 + 10)))
    if not out or out[0] != a:
        out = [a] + [d for d in out if d > a]
    return out[: n + 1]


def final_bars(df: pd.DataFrame | pd.Series, now: datetime | None = None):
    """Drop rows whose session is not final yet at `now` (default: the current time)."""
    if df is None or len(df) == 0:
        return df
    now = now or datetime.now(timezone.utc)
    idx = pd.to_datetime(df.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    idx = idx.normalize()
    keep = [is_final(d, now) if d.date() >= (now - timedelta(days=2)).date() else True for d in idx]
    return df[pd.Series(keep, index=df.index).to_numpy()]


def missing_sessions(index, as_of: date, horizon: int) -> list[date]:
    """Sessions from as_of to as_of + horizon sessions that are not in `index`."""
    have = set(pd.to_datetime(index).normalize())
    want = sessions_after(as_of, horizon)
    return [d.date() for d in want if d not in have]

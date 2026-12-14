"""Helpers shared by the page scripts."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from app import charts, data, theme
from app.i18n import lang, tr

TH_MONTHS = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]
TH_DAYS = ["จ.", "อ.", "พ.", "พฤ.", "ศ.", "ส.", "อา."]


def ctx() -> dict:
    return st.session_state["ctx"]


def source_names() -> dict[str, str]:
    return {s: tr(s) for s in data.SOURCES}


def direction_pill(direction: str) -> str:
    return theme.pill(tr(direction), direction)


def fmt_date(d: date, year: bool = False) -> str:
    if lang() == "th":
        return f"{d.day} {TH_MONTHS[d.month - 1]}" + (f" {d.year}" if year else "")
    return f"{d.strftime('%b')} {d.day}" + (f", {d.year}" if year else "")


def fmt_run(dt_utc: datetime) -> str:
    """The run time in the viewer's time zone when the browser reports one, else UTC."""
    tz_name = None
    try:
        tz_name = st.context.timezone
    except Exception:
        pass
    try:
        from zoneinfo import ZoneInfo
        local = dt_utc.astimezone(ZoneInfo(tz_name)) if tz_name else dt_utc
    except Exception:
        local, tz_name = dt_utc, None
    suffix = "" if tz_name else " UTC"
    day = TH_DAYS[local.weekday()] if lang() == "th" else local.strftime("%a")
    return f"{day} {fmt_date(local.date())} {local:%H:%M}{suffix}"


def expected_as_of(now_utc: datetime) -> date:
    """The newest as_of the daily run should have written by now: runs start 21:30 UTC on weekdays."""
    d = now_utc.date() if now_utc.hour * 60 + now_utc.minute >= 23 * 60 else now_utc.date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def fresh_state(latest: date | None, now_utc: datetime) -> str:
    """ok: the newest data is the newest expected; late: one weekday behind; old: more."""
    if latest is None:
        return "old"
    exp, gap, d = expected_as_of(now_utc), 0, latest
    while d < exp:
        d += timedelta(days=1)
        gap += d.weekday() < 5
    return "ok" if gap == 0 else ("late" if gap == 1 else "old")


def fresh_html(signals: pd.DataFrame, mode: str) -> str:
    """'Data to 11 Dec ●' for the top bar; the dot is green when up to date, ochre one day behind, red older."""
    if mode == "sample":
        return (f'<span class="fresh" title="{theme.esc(tr("sample_short"))}"><span class="dot late"></span>'
                f'<span class="ft">{theme.esc(tr("sample_short"))}</span></span>')
    latest = pd.to_datetime(signals["as_of"].max()).date() if not signals.empty else None
    state = fresh_state(latest, datetime.now(timezone.utc))
    tip = {"ok": tr("fresh_ok"), "late": tr("fresh_late"), "old": tr("fresh_old")}[state]
    return (f'<span class="fresh" title="{theme.esc(tip)}"><span class="dot {state}"></span>'
            f'<span class="ft">{theme.esc(tr("data_to"))} {theme.esc(fmt_date(latest) if latest else "–")}</span></span>')


def freshness_line(signals: pd.DataFrame) -> None:
    latest = signals["as_of"].max() if not signals.empty else None
    left = f"{tr('last_data')} <b>{theme.esc(fmt_date(latest, year=True)) if latest else '–'}</b>"
    right = f"{tr('next_run')} <b>{theme.esc(fmt_run(data.next_run(datetime.now(timezone.utc))))}</b>"
    theme.hero_meta(left, right)


def arrow(direction: str) -> str:
    return {"up": "↑", "down": "↓"}.get(direction, "→")


def bar_color(direction: str) -> str:
    return theme.pal().DIRECTION_COLORS.get(direction, theme.pal().SLATE)


def axis_labels(days: list, k: int = 5) -> list[str]:
    if not days:
        return []
    idx = sorted({round(i * (len(days) - 1) / max(k - 1, 1)) for i in range(k)})
    return [fmt_date(days[i]) for i in idx]


INTERVALS = ["15m", "1h", "1D"]


def price_chart(ticker: str, signals: pd.DataFrame, show_sources: list[str], key: str = "chart",
                price_lines: list[dict] | None = None, height: int = 440, default: str = "1h") -> None:
    """TradingView candles with signal markers and optional horizontal lines (entry, targets, stop).
    15m / 1h show the last weeks in detail; 1D the whole period. Falls back to the daily runner's close cache."""
    interval = st.segmented_control(tr("timeframe"), INTERVALS, default=default, key=f"{key}_tf",
                                    label_visibility="collapsed") or "1D"
    frames = ctx()["frames"]
    ohlc = None
    if interval != "1D" and ticker not in frames.prices:  # sample data is daily only
        ohlc = data.fetch_intraday(ticker, interval)
    if ohlc is None or ohlc.empty:
        interval = "1D"
        ohlc = data.prices_for(frames, ticker)
    if ohlc is None or ohlc.empty:
        from app import prices
        ohlc = prices.series(ticker)
    if ohlc is None or ohlc.empty:
        st.caption(tr("no_prices"))
        return
    sel = signals[(signals["ticker"] == ticker) & signals["source"].isin(show_sources)] if not signals.empty else signals
    markers = charts.signal_markers(sel) if not sel.empty else []
    components.html(charts.tradingview_html(ticker, ohlc, markers, interval=interval, height=height - 20,
                                            price_lines=price_lines, legend_html=""), height=height)

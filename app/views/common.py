"""Helpers shared by the page scripts."""

from __future__ import annotations

from datetime import date, datetime, timezone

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
    return d.strftime("%b %-d" + (", %Y" if year else ""))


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


def price_chart(ticker: str, signals: pd.DataFrame, show_sources: list[str]) -> None:
    ohlc = data.prices_for(ctx()["frames"], ticker)
    if ohlc is None or ohlc.empty:
        st.caption(tr("no_prices"))
        return
    sel = signals[(signals["ticker"] == ticker) & signals["source"].isin(show_sources)]
    components.html(charts.tradingview_html(ticker, ohlc, charts.signal_markers(sel)), height=440)

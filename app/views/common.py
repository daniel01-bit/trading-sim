"""Helpers shared by the page scripts."""

from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components

from app import charts, data, theme
from app.i18n import tr


def ctx() -> dict:
    return st.session_state["ctx"]


def source_names() -> dict[str, str]:
    return {s: tr(s) for s in data.SOURCES}


def direction_pill(direction: str) -> str:
    return theme.pill(tr(direction), direction)


def price_chart(ticker: str, signals) -> None:
    ohlc = data.prices_for(ctx()["frames"], ticker)
    if ohlc is None or ohlc.empty:
        st.info(tr("no_prices"))
        return
    markers = charts.signal_markers(signals[signals["ticker"] == ticker])
    components.html(charts.tradingview_html(ticker, ohlc, markers), height=440)

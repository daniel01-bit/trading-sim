"""Quant signal computed on the spot for a stock the daily run does not cover (My stocks).

Same code as the daily run (trading_sim.daily.quant_signal), on 2 years of daily prices.
Shown on the page only; never written to the ledger.
"""

from __future__ import annotations

from datetime import UTC, datetime

import streamlit as st


def _last_closed_day(index) -> object:
    """The last bar whose session has closed (drop today's bar before 21:00 UTC)."""
    days = [ts.date() for ts in index]
    now = datetime.now(UTC)
    if days and days[-1] == now.date() and now.hour < 21:
        days = days[:-1]
    return days[-1] if days else None


@st.cache_data(ttl=3600, show_spinner=False)
def live_quant(ticker: str) -> dict | None:
    try:
        from trading_sim.daily import quant_signal
        from trading_sim.quant.data import fetch_ohlcv
        ohlcv = fetch_ohlcv(ticker, "2y")
        spy = fetch_ohlcv("SPY", "2y")["close"]
        as_of = _last_closed_day(ohlcv["close"].dropna().index)
        if as_of is None:
            return None
        s = quant_signal(ticker, as_of, ohlcv, spy)
    except Exception:
        return None
    p = float(s.prob_up)
    return {"ticker": ticker, "as_of": as_of, "source": "quant", "prob_up": p, "confidence": float(s.confidence),
            "direction": "up" if p > 0.5 else ("down" if p < 0.5 else "flat"), "meta": dict(s.meta), "live": True}

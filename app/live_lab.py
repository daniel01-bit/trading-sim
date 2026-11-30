"""reversal / news_split computed on the spot, for stocks the daily run has not recorded yet (or at all).

Same rules as the daily run (trading_sim.strategies.reversal); the news window is the same too: from 20:00 UTC on
the session before as_of until now. Shown on the page only; never written to the ledger, never scored.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import streamlit as st

from app.live_quant import _last_closed_day


def _direction(p: float) -> str:
    return "up" if p > 0.5 else ("down" if p < 0.5 else "flat")


def _news_times(ticker: str) -> list[datetime] | None:
    try:
        import yfinance as yf

        from trading_sim.council.data_fetcher import _parse_news_items
        items = _parse_news_items(yf.Ticker(ticker).news or [], max_items=50)
    except Exception:
        return None
    out = []
    for it in items:
        try:
            out.append(datetime.fromisoformat(str(it.published_at).replace("Z", "+00:00")))
        except ValueError:
            continue
    return out


@st.cache_data(ttl=1800, show_spinner=False)
def live_candidates(ticker: str) -> list[dict]:
    """[reversal, news_split] rows (news_split only when the news could be read). Empty on failure."""
    try:
        from trading_sim.quant.data import fetch_ohlcv
        from trading_sim.strategies.reversal import news_split_signal, reversal_signal
        close = fetch_ohlcv(ticker, "6mo")["close"].dropna()
        spy = fetch_ohlcv("SPY", "6mo")["close"].dropna()
        as_of = _last_closed_day(close.index)
        if as_of is None:
            return []
        sigs = [reversal_signal(ticker, as_of, close, spy)]
        prev = [ts.date() for ts in spy.index if ts.date() < as_of]
        news = _news_times(ticker)
        if prev and news is not None:
            window = (datetime.combine(prev[-1], datetime.min.time(), UTC) + timedelta(hours=20), datetime.now(UTC))
            sigs.append(news_split_signal(ticker, as_of, close, spy, news, window))
    except Exception:
        return []
    return [{"ticker": ticker, "as_of": as_of, "source": s.source.value, "prob_up": float(s.prob_up),
             "confidence": float(s.confidence), "direction": _direction(float(s.prob_up)),
             "meta": dict(s.meta), "live": True} for s in sigs]

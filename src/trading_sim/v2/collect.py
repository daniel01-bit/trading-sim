"""Network fetchers (yfinance) for the v2 sources. Kept apart so everything else is testable
offline; each function returns plain data and raises on failure (callers log and go on)."""

from __future__ import annotations

from datetime import date, datetime, time, timezone

import numpy as np
import pandas as pd

from trading_sim.v2.earnings import NEW_YORK, EarningsEvent


def fetch_history(ticker: str, start: str = "2014-01-01", want: date | None = None, tries: int = 3,
                  wait: float = 5.0) -> pd.DataFrame:
    """Daily split/dividend-adjusted OHLCV, lower-case columns, tz-naive date index.

    Retries when Yahoo fails, and, with `want`, when the close of that session is still missing (17 Dec
    2026: 13 of 70 names had no bar yet, so quant_5d lost them for the day). After the last try a late
    history is returned as it is; an error is raised."""
    import logging
    import time as _time

    df = None
    for k in range(tries):
        last = k == tries - 1
        try:
            df = _fetch_once(ticker, start)
            closes = df["close"].dropna()
            if want is None or (len(closes) and closes.index[-1].date() >= want) or last:
                return df
            why = f"no {want} close yet"
        except Exception as exc:
            if last:
                raise
            why = str(exc)
        logging.getLogger(__name__).warning("%s: %s, retrying", ticker, why)
        _time.sleep(wait * (k + 1))
    return df


def _fetch_once(ticker: str, start: str) -> pd.DataFrame:
    import yfinance as yf

    df = yf.Ticker(ticker).history(start=start, auto_adjust=True)
    if df is None or df.empty:
        raise ValueError(f"no history for {ticker}")
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
    idx = pd.to_datetime(df.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize()
    return df[~df.index.duplicated(keep="last")].sort_index()


def fetch_earnings(ticker: str, limit: int = 60) -> list[dict]:
    """Past and upcoming announcement dates. `announced` is ISO; time_known False when yfinance
    reports midnight (time not given)."""
    import yfinance as yf

    df = yf.Ticker(ticker).get_earnings_dates(limit=limit)
    if df is None or df.empty:
        return []
    out = []
    for ts, r in df.iterrows():
        ts = pd.Timestamp(ts)
        if ts.tzinfo is None:
            ts = ts.tz_localize(NEW_YORK)
        local = ts.tz_convert(NEW_YORK)
        known = local.time() != time(0, 0)

        def f(k):
            v = r.get(k)
            return None if v is None or (isinstance(v, float) and np.isnan(v)) else float(v)

        out.append({"announced": local.isoformat() if known else local.date().isoformat(), "time_known": known,
                    "eps_estimate": f("EPS Estimate"), "eps_actual": f("Reported EPS"), "surprise_pct": f("Surprise(%)")})
    return out


def to_events(ticker: str, rows: pd.DataFrame | list[dict]) -> list[EarningsEvent]:
    """aux_store earnings rows (or fetch_earnings dicts) -> EarningsEvent list."""
    recs = rows.to_dict("records") if isinstance(rows, pd.DataFrame) else rows
    out = []
    for r in recs:
        s = str(r["announced"])
        when = datetime.fromisoformat(s) if "T" in s else datetime.combine(date.fromisoformat(s), time(0, 0))
        out.append(EarningsEvent(ticker.upper(), when, r.get("eps_estimate"), r.get("eps_actual"), r.get("surprise_pct")))
    return out


def fetch_iv_snapshot(ticker: str, as_of: date, target_dte: int = 30) -> dict:
    import yfinance as yf

    t = yf.Ticker(ticker)
    exps = list(t.options or [])
    if not exps:
        raise ValueError(f"no options for {ticker}")
    dtes = [(abs((date.fromisoformat(e) - as_of).days - target_dte), e) for e in exps
            if (date.fromisoformat(e) - as_of).days >= 7]
    if not dtes:
        raise ValueError("no expiry >= 7 days")
    exp = min(dtes)[1]
    ch = t.option_chain(exp)
    spot = float(t.history(period="5d")["Close"].dropna().iloc[-1])
    calls, puts = ch.calls, ch.puts
    c = calls.iloc[(calls["strike"] - spot).abs().argsort()[:1]]
    p = puts.iloc[(puts["strike"] - spot).abs().argsort()[:1]]
    cv, pv = float(calls["volume"].fillna(0).sum()), float(puts["volume"].fillna(0).sum())
    co, po = float(calls["openInterest"].fillna(0).sum()), float(puts["openInterest"].fillna(0).sum())
    return {"expiry": exp, "dte": (date.fromisoformat(exp) - as_of).days, "spot": spot,
            "atm_iv_call": float(c["impliedVolatility"].iloc[0]), "atm_iv_put": float(p["impliedVolatility"].iloc[0]),
            "put_call_volume": pv / cv if cv > 0 else None, "put_call_oi": po / co if co > 0 else None}


def fetch_news(ticker: str, max_items: int = 50) -> list[dict]:
    import yfinance as yf

    from trading_sim.council.data_fetcher import _parse_news_items
    from trading_sim.council.news_ranker import classify_news_tier

    out = []
    for it in _parse_news_items(yf.Ticker(ticker).news or [], max_items=max_items):
        out.append({"title": it.title, "publisher": it.publisher, "published_at": it.published_at,
                    "summary": it.summary, "url": it.url, "tier": classify_news_tier(it.title, it.publisher)})
    return out


def utcnow() -> datetime:
    return datetime.now(timezone.utc)

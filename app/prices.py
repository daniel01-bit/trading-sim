"""Latest prices for the screener: last close, change on the day, and a one-month spark line.

Read-only. First the daily runner's own price cache (data/quant/price_cache.db, also on the collected-data branch,
downloaded at most hourly like the ledger), then yfinance in one batch for tickers the cache lacks (mid-caps).
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
import time
from pathlib import Path

import pandas as pd
import streamlit as st

CACHE_ENV = "TRADING_SIM_PRICE_CACHE"
CACHE_URL_ENV = "TRADING_SIM_PRICE_CACHE_URL"
DEFAULT_CACHE = Path(__file__).resolve().parent.parent / "data" / "quant" / "price_cache.db"
DEFAULT_URL = "https://raw.githubusercontent.com/daniel01-bit/trading-sim/collected-data/data/quant/price_cache.db"
SPARK_DAYS = 22  # about one month of sessions


def _cache_path() -> Path | None:
    p = os.environ.get(CACHE_ENV, "").strip()
    local = Path(p) if p else DEFAULT_CACHE
    if local.is_file():
        return local
    url = os.environ.get(CACHE_URL_ENV, DEFAULT_URL).strip()
    if not url:
        return None
    got = _download(url, int(time.time() // 3600))
    return Path(got) if got else None


@st.cache_data(show_spinner=False)
def _download(url: str, hour: int) -> str | None:
    import urllib.request
    target = Path(tempfile.gettempdir()) / "trading-sim-price-cache.db"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            body = r.read()
    except Exception:
        return None
    if not body.startswith(b"SQLite format 3"):
        return None
    tmp = target.with_suffix(".tmp")
    tmp.write_bytes(body)
    os.replace(tmp, target)
    return str(target)


@st.cache_data(ttl=3600, show_spinner=False)
def _from_cache(path: str, mtime: float) -> pd.DataFrame:
    """Long frame: ticker, date, close (the longest cached period per ticker)."""
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        df = pd.read_sql_query("SELECT ticker, period, dt, close FROM price_cache", con)
        con.close()
    except Exception:
        return pd.DataFrame(columns=["ticker", "date", "close"])
    df["date"] = pd.to_datetime(df["dt"], errors="coerce")
    df = df.dropna(subset=["date", "close"]).sort_values(["ticker", "date"])
    return df.drop_duplicates(["ticker", "date"], keep="last")[["ticker", "date", "close"]]


@st.cache_data(ttl=3600, show_spinner=False)
def _from_yf(tickers: tuple[str, ...]) -> pd.DataFrame:
    if not tickers:
        return pd.DataFrame(columns=["ticker", "date", "close"])
    try:
        import yfinance as yf
        raw = yf.download(list(tickers), period="3mo", interval="1d", auto_adjust=True, progress=False,
                          group_by="column", threads=True)
    except Exception:
        return pd.DataFrame(columns=["ticker", "date", "close"])
    if raw is None or raw.empty or "Close" not in raw:
        return pd.DataFrame(columns=["ticker", "date", "close"])
    close = raw["Close"]
    if isinstance(close, pd.Series):
        close = close.to_frame(tickers[0])
    long = close.reset_index().melt(id_vars=close.index.name or "Date", var_name="ticker", value_name="close")
    long = long.rename(columns={close.index.name or "Date": "date"}).dropna(subset=["close"])
    long["date"] = pd.to_datetime(long["date"]).dt.tz_localize(None)
    return long[["ticker", "date", "close"]]


def closes(tickers: list[str]) -> pd.DataFrame:
    """Long frame ticker, date, close for as many of `tickers` as can be found."""
    path = _cache_path()
    base = _from_cache(str(path), path.stat().st_mtime) if path else pd.DataFrame(columns=["ticker", "date", "close"])
    base = base[base["ticker"].isin(tickers)]
    missing = tuple(sorted(set(tickers) - set(base["ticker"])))
    if missing:
        base = pd.concat([base, _from_yf(missing)], ignore_index=True)
    return base


def snapshot(tickers: list[str]) -> pd.DataFrame:
    """Per ticker: price (last close), change (vs previous close), spark (last ~month of closes), price_date."""
    cols = ["ticker", "price", "change", "spark", "price_date"]
    df = closes(list(tickers))
    if df.empty:
        return pd.DataFrame(columns=cols)
    out = []
    for tk, g in df.sort_values("date").groupby("ticker"):
        c = g["close"].astype(float).tolist()
        out.append({"ticker": tk, "price": c[-1], "change": (c[-1] / c[-2] - 1) if len(c) > 1 and c[-2] else None,
                    "spark": c[-SPARK_DAYS:], "price_date": g["date"].iloc[-1].date()})
    return pd.DataFrame(out, columns=cols)


def series(ticker: str) -> pd.DataFrame | None:
    """Daily closes for one ticker, indexed by date (for the detail chart when OHLC is not available)."""
    df = closes([ticker])
    if df.empty:
        return None
    g = df[df["ticker"] == ticker].sort_values("date")
    return g.set_index("date")[["close"]].rename(columns={"close": "Close"})


def snapshot_from_frames(price_frames: dict[str, pd.DataFrame], tickers: list[str]) -> pd.DataFrame:
    """Same shape as snapshot(), from in-memory daily OHLC (sample mode)."""
    rows = []
    for tk in tickers:
        df = price_frames.get(tk)
        if df is None or df.empty:
            continue
        c = df["Close"].astype(float).tolist()
        rows.append({"ticker": tk, "price": c[-1], "change": c[-1] / c[-2] - 1 if len(c) > 1 else None,
                     "spark": c[-SPARK_DAYS:], "price_date": df.index[-1].date()})
    return pd.DataFrame(rows, columns=["ticker", "price", "change", "spark", "price_date"])

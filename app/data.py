"""Loading and shaping ledger data for the pages. Read-only: nothing here writes to the ledger."""

from __future__ import annotations

import os
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime  # noqa: F401  (used in type hints)
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from trading_sim.ledger import Ledger

LEDGER_ENV = "TRADING_SIM_LEDGER"
DEFAULT_LEDGER = Path(__file__).resolve().parent.parent / "data" / "ledger.db"  # same default as the daily runner
URL_ENV = "TRADING_SIM_LEDGER_URL"  # set to "" to disable the download
DEFAULT_URL = "https://raw.githubusercontent.com/daniel01-bit/trading-sim/collected-data/data/ledger.db"
SOURCES = ["council", "quant", "combined"]
BASELINES = ["random", "always_up"]  # reference sources every signal source must beat
CANDIDATES = ["reversal", "news_split", "earnings_drift", "news_event"]  # research: scored, no BUY / SELL on Today
# New version (roadmap 2026-12): sources that run beside the original ones and are judged on the same criteria.
# quant_5d writes a trade plan in meta["plan"] (docs/signal-meta.md); combined_v2 mixes calibrated sources.
V2_SOURCES = ["quant_5d", "combined_v2"]
EXTRA_BASELINES = ["follow_spy"]  # shown next to the baselines; the pre-registered verdict still uses BASELINES
TRADE_COLUMNS = ["signal_id", "ticker", "as_of", "source", "entry_date", "entry_px", "exit_date", "exit_px",
                 "exit_reason", "r_multiple", "ret", "spy_ret", "hold_days", "mfe", "mae", "selected", "size_pct"]


@dataclass
class Frames:
    signals: pd.DataFrame
    outcomes: pd.DataFrame
    prices: dict[str, pd.DataFrame]
    mode: str  # "sample" or "ledger"
    path: str | None = None
    trades: pd.DataFrame | None = None  # closed paper trades (trade_results), when the ledger has them


def empty_trades() -> pd.DataFrame:
    return pd.DataFrame(columns=TRADE_COLUMNS)


def ledger_path() -> Path | None:
    """$TRADING_SIM_LEDGER, else data/ledger.db, else a copy downloaded from the collected-data branch."""
    p = os.environ.get(LEDGER_ENV, "").strip()
    local = Path(p) if p else DEFAULT_LEDGER
    if local.is_file():
        return local
    url = os.environ.get(URL_ENV, DEFAULT_URL).strip()
    if not url:
        return None
    hour = int(time.time() // 3600)  # refresh at most hourly
    path = _download(url, hour)
    return Path(path) if path else None


@st.cache_data(show_spinner=False)
def _download(url: str, hour: int) -> str | None:
    import urllib.request
    target = Path(tempfile.gettempdir()) / "trading-sim-ledger.db"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            body = r.read()
    except Exception:
        return None
    if not body.startswith(b"SQLite format 3"):
        return None
    tmp = target.with_suffix(".db.tmp")
    tmp.write_bytes(body)
    os.replace(tmp, target)
    return str(target)


@st.cache_data(show_spinner=False)
def _load_ledger(path: str, mtime: float) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    ledger = Ledger(path)
    try:
        trades = empty_trades()
        if hasattr(ledger, "list_trade_results"):  # added by the new version; older ledgers have no such table
            try:
                trades = ledger.list_trade_results()
                for col in ("entry_date", "exit_date"):  # stored as ISO text
                    if col in trades:
                        trades[col] = pd.to_datetime(trades[col], errors="coerce").dt.date
            except Exception:
                trades = empty_trades()
        return ledger.list_signals(), ledger.list_outcomes(), trades
    finally:
        ledger.close()


@st.cache_data(show_spinner=False)
def _load_sample() -> tuple[pd.DataFrame, pd.DataFrame, dict[str, pd.DataFrame], pd.DataFrame]:
    from app.sample import build_sample, build_sample_v2
    ledger, prices = build_sample()
    try:
        sig, out = ledger.list_signals(), ledger.list_outcomes()
        s2, o2, trades = build_sample_v2(prices)
        return (pd.concat([sig, s2], ignore_index=True), pd.concat([out, o2], ignore_index=True), prices, trades)
    finally:
        ledger.close()


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_prices(ticker: str, start: date) -> pd.DataFrame | None:
    """Daily OHLCV from yfinance if it is installed and reachable, else None."""
    try:
        import yfinance as yf
        df = yf.Ticker(ticker).history(start=pd.Timestamp(start) - pd.Timedelta(days=40), interval="1d",
                                       auto_adjust=True)
    except Exception:
        return None
    if df is None or df.empty:
        return None
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    return df[[c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]]


INTRADAY_PERIOD = {"15m": "1mo", "1h": "6mo"}


@st.cache_data(ttl=900, show_spinner=False)
def fetch_intraday(ticker: str, interval: str) -> pd.DataFrame | None:
    """15-minute or hourly OHLCV from yfinance (exchange wall-clock time), else None."""
    try:
        import yfinance as yf
        df = yf.Ticker(ticker).history(period=INTRADAY_PERIOD.get(interval, "1mo"), interval=interval,
                                       auto_adjust=True)
    except Exception:
        return None
    if df is None or df.empty:
        return None
    idx = pd.to_datetime(df.index)
    df.index = idx.tz_localize(None) if idx.tz is not None else idx
    return df[[c for c in ["Open", "High", "Low", "Close", "Volume"] if c in df.columns]]


def load() -> Frames:
    path = ledger_path()
    if path is not None:
        sig, out, trades = _load_ledger(str(path), path.stat().st_mtime)
        return Frames(sig, out, {}, "ledger", str(path), trades)
    sig, out, prices, trades = _load_sample()
    return Frames(sig, out, prices, "sample", None, trades)


def prices_for(frames: Frames, ticker: str) -> pd.DataFrame | None:
    if ticker in frames.prices:
        return frames.prices[ticker]
    sig = frames.signals[frames.signals["ticker"] == ticker]
    start = sig["as_of"].min() if not sig.empty else date.today()
    return fetch_prices(ticker, start)


def apply_filters(df: pd.DataFrame, start: date, end: date, tickers: list[str], sources: list[str]) -> pd.DataFrame:
    if df.empty:
        return df
    m = (df["as_of"] >= start) & (df["as_of"] <= end) & df["source"].isin(sources)
    if tickers:
        m &= df["ticker"].isin(tickers)
    return df[m]


def pending(signals: pd.DataFrame, outcomes: pd.DataFrame) -> pd.DataFrame:
    """Signals that have no outcome yet."""
    return signals[~signals["id"].isin(outcomes["signal_id"])]


def today_table(signals: pd.DataFrame, as_of: date) -> pd.DataFrame:
    """One row per ticker on `as_of`: prob_up and direction per source, plus a disagreement flag."""
    day = signals[signals["as_of"] == as_of]
    if day.empty:
        return pd.DataFrame(columns=["ticker", "disagree"])
    prob = day.pivot_table(index="ticker", columns="source", values="prob_up", aggfunc="first")
    dirs = day.pivot_table(index="ticker", columns="source", values="direction", aggfunc="first")
    table = pd.DataFrame(index=prob.index)
    for s in SOURCES:
        if s in prob.columns:
            table[f"{s}_prob"] = prob[s]
            table[f"{s}_dir"] = dirs[s]
    c, q = table.get("council_dir"), table.get("quant_dir")
    if c is not None and q is not None:
        table["disagree"] = ((c == "up") & (q == "down")) | ((c == "down") & (q == "up"))
    else:
        table["disagree"] = False
    return table.reset_index()


# ---- small summaries for the hero panels -------------------------------------------------

RUN_HOUR_UTC, RUN_MINUTE_UTC = 21, 30  # .github/workflows/daily.yml: "30 21 * * 1-5"


def next_run(now_utc: "datetime") -> "datetime":
    """Next scheduled daily run (weekdays 21:30 UTC) strictly after `now_utc` (tz-aware UTC)."""
    from datetime import timedelta
    cand = now_utc.replace(hour=RUN_HOUR_UTC, minute=RUN_MINUTE_UTC, second=0, microsecond=0)
    if cand <= now_utc:
        cand += timedelta(days=1)
    while cand.weekday() >= 5:
        cand += timedelta(days=1)
    return cand


def per_day(df: pd.DataFrame, days: list) -> list[int]:
    counts = df.groupby("as_of").size() if not df.empty else pd.Series(dtype=int)
    return [int(counts.get(d, 0)) for d in days]


def lead_signal(day: pd.DataFrame) -> pd.DataFrame:
    """One row per ticker: the combined signal if present, else council, else quant."""
    order = {s: i for i, s in enumerate(["combined", "council", "quant"])}
    d = day.assign(_o=day["source"].map(order)).sort_values(["ticker", "_o"])
    return d.drop_duplicates("ticker").drop(columns="_o")


def up_share_per_day(df: pd.DataFrame, days: list) -> list[float]:
    """Share of signals pointing up on each day: the models' mood, used for the Today bar strip."""
    if df.empty:
        return [0.0 for _ in days]
    share = (df["direction"] == "up").groupby(df["as_of"]).mean()
    return [float(share.get(d, 0.0)) for d in days]


def baseline_brier(outcomes: pd.DataFrame, baselines: pd.DataFrame, source: str) -> dict[str, float | None]:
    """Mean Brier of `source` and of each baseline on the same (ticker, as_of) pairs only."""
    src = outcomes[outcomes["source"] == source][["ticker", "as_of", "brier"]]
    out: dict[str, float | None] = {}
    for b in BASELINES:
        base = baselines[baselines["source"] == b][["ticker", "as_of", "brier"]]
        m = src.merge(base, on=["ticker", "as_of"], suffixes=("", "_b"))
        out[b] = None if m.empty else float(m["brier_b"].mean())
        out[f"{source}_vs_{b}"] = None if m.empty else float(m["brier"].mean())
    return out

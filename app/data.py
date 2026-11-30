"""Loading and shaping ledger data for the pages. Read-only: nothing here writes to the ledger."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from trading_sim.ledger import Ledger

LEDGER_ENV = "TRADING_SIM_LEDGER"
SOURCES = ["council", "quant", "combined"]


@dataclass
class Frames:
    signals: pd.DataFrame
    outcomes: pd.DataFrame
    prices: dict[str, pd.DataFrame]
    mode: str  # "sample" or "ledger"
    path: str | None = None


def ledger_path() -> Path | None:
    p = os.environ.get(LEDGER_ENV, "").strip()
    return Path(p) if p and Path(p).is_file() else None


@st.cache_data(show_spinner=False)
def _load_ledger(path: str, mtime: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    ledger = Ledger(path)
    try:
        return ledger.list_signals(), ledger.list_outcomes()
    finally:
        ledger.close()


@st.cache_data(show_spinner=False)
def _load_sample() -> tuple[pd.DataFrame, pd.DataFrame, dict[str, pd.DataFrame]]:
    from app.sample import build_sample
    ledger, prices = build_sample()
    try:
        return ledger.list_signals(), ledger.list_outcomes(), prices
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


def load() -> Frames:
    path = ledger_path()
    if path is not None:
        sig, out = _load_ledger(str(path), path.stat().st_mtime)
        return Frames(sig, out, {}, "ledger", str(path))
    sig, out, prices = _load_sample()
    return Frames(sig, out, prices, "sample")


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

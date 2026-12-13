"""Stock picker helpers: curated groups (as in AI Stock Council Sim's Quick Pick) and a 7-day mover scan."""

from __future__ import annotations

from datetime import timedelta

import pandas as pd
import streamlit as st

STOCK_GROUPS: dict[str, tuple[str, ...]] = {
    "AI & Semiconductors": ("NVDA", "AMD", "AVGO", "TSM", "MU", "ARM", "SMCI", "MRVL"),
    "Mega-Cap Tech": ("AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "NFLX", "PLTR"),
    "Value & Finance": ("BRK-B", "JPM", "UNH", "LLY", "COST", "XOM", "V", "WMT"),
    "ETFs & Safe-Haven": ("SPY", "QQQ", "SOXX", "GLD", "TLT", "IWM", "XLE", "XLF"),
}
try:  # mid-caps watched by the new version (Core: trading_sim.v2.universe)
    from trading_sim.v2.universe import MID_40 as _MID
    STOCK_GROUPS["Mid-caps (new version)"] = tuple(_MID)
except Exception:  # older checkout without v2
    pass
GROUP_TH = {"Mid-caps (new version)": "หุ้นขนาดกลาง (เวอร์ชันใหม่)","AI & Semiconductors": "AI และชิป", "Mega-Cap Tech": "เทคยักษ์ใหญ่",
            "Value & Finance": "หุ้นคุณค่าและการเงิน", "ETFs & Safe-Haven": "ETF และสินทรัพย์ปลอดภัย"}


def all_tickers() -> list[str]:
    return list(dict.fromkeys(t for g in STOCK_GROUPS.values() for t in g))


def heat(pct: float) -> str:
    if pct >= 5:
        return "🔥"
    if pct <= -5:
        return "❄️"
    if pct >= 2:
        return "📈"
    if pct <= -2:
        return "📉"
    return "⚖️"


def _move_7d(closes: pd.Series) -> float | None:
    c = closes.dropna()
    if len(c) < 2:
        return None
    older = c[c.index <= c.index[-1] - timedelta(days=7)]
    start = float(older.iloc[-1]) if len(older) else float(c.iloc[0])
    return None if start <= 0 else (float(c.iloc[-1]) / start - 1) * 100


@st.cache_data(ttl=900, show_spinner=False)
def hot_7d(tickers: tuple[str, ...], top_n: int = 8) -> list[tuple[str, float]]:
    """Tickers ranked by the size of their 7-day price move (no indicators). Empty if prices are unreachable."""
    try:
        import yfinance as yf
        raw = yf.download(list(tickers), period="1mo", interval="1d", auto_adjust=True, progress=False,
                          group_by="ticker", threads=True)
    except Exception:
        return []
    rows = []
    for t in tickers:
        try:
            closes = raw[t]["Close"] if len(tickers) > 1 else raw["Close"]
        except Exception:
            continue
        m = _move_7d(closes)
        if m is not None:
            rows.append((t, round(m, 2)))
    return sorted(rows, key=lambda r: abs(r[1]), reverse=True)[:top_n]

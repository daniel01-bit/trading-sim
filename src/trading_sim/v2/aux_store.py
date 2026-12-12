"""SQLite store for the extra data the v2 sources collect each day (data/aux.db).

Collected from 2026-12-13 so that later studies (event study for news half-lives, IV as an
early warning, earnings rules) have forward data that cannot be backfilled later:
    earnings      announcement dates with EPS estimate / actual / surprise
    iv_snapshot   one options snapshot per ticker per day (near-30-day expiry, ATM IV, put/call)
    news_items    every headline seen, with publisher and source tier
    market_close  VIX and sector ETF closes
First write wins everywhere, like the ledger.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS earnings (
    ticker TEXT NOT NULL, announced TEXT NOT NULL, time_known INTEGER NOT NULL,
    eps_estimate REAL, eps_actual REAL, surprise_pct REAL, fetched_at TEXT NOT NULL,
    PRIMARY KEY (ticker, announced)
);
CREATE TABLE IF NOT EXISTS iv_snapshot (
    ticker TEXT NOT NULL, as_of TEXT NOT NULL, expiry TEXT, dte INTEGER, spot REAL,
    atm_iv_call REAL, atm_iv_put REAL, put_call_volume REAL, put_call_oi REAL, fetched_at TEXT NOT NULL,
    PRIMARY KEY (ticker, as_of)
);
CREATE TABLE IF NOT EXISTS news_items (
    ticker TEXT NOT NULL, title TEXT NOT NULL, publisher TEXT, tier INTEGER, published_at TEXT,
    url TEXT, first_seen TEXT NOT NULL,
    PRIMARY KEY (ticker, title)
);
CREATE TABLE IF NOT EXISTS market_close (
    symbol TEXT NOT NULL, as_of TEXT NOT NULL, close REAL NOT NULL,
    PRIMARY KEY (symbol, as_of)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AuxStore:
    def __init__(self, path: str | Path = ":memory:") -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def add_earnings(self, ticker: str, rows: list[dict]) -> int:
        n = 0
        for r in rows:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO earnings VALUES (?, ?, ?, ?, ?, ?, ?)",
                (ticker.upper(), r["announced"], int(bool(r.get("time_known", True))), r.get("eps_estimate"),
                 r.get("eps_actual"), r.get("surprise_pct"), _now()))
            if cur.rowcount == 0 and r.get("eps_actual") is not None:
                # the actual arrives after the date was first seen: fill it in, never overwrite
                self.conn.execute(
                    "UPDATE earnings SET eps_actual=?, surprise_pct=? WHERE ticker=? AND announced=? AND eps_actual IS NULL",
                    (r.get("eps_actual"), r.get("surprise_pct"), ticker.upper(), r["announced"]))
            n += cur.rowcount
        self.conn.commit()
        return n

    def earnings(self, ticker: str | None = None) -> pd.DataFrame:
        sql, args = "SELECT * FROM earnings", []
        if ticker:
            sql += " WHERE ticker=?"
            args.append(ticker.upper())
        return pd.read_sql_query(sql + " ORDER BY ticker, announced", self.conn, params=args)

    def add_iv(self, ticker: str, as_of: date, snap: dict) -> bool:
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO iv_snapshot VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ticker.upper(), as_of.isoformat(), snap.get("expiry"), snap.get("dte"), snap.get("spot"),
             snap.get("atm_iv_call"), snap.get("atm_iv_put"), snap.get("put_call_volume"), snap.get("put_call_oi"), _now()))
        self.conn.commit()
        return cur.rowcount > 0

    def add_news(self, ticker: str, items: list[dict]) -> int:
        n = 0
        for it in items:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO news_items VALUES (?, ?, ?, ?, ?, ?, ?)",
                (ticker.upper(), it["title"], it.get("publisher"), it.get("tier"), it.get("published_at"),
                 it.get("url"), _now()))
            n += cur.rowcount
        self.conn.commit()
        return n

    def add_closes(self, symbol: str, closes: pd.Series) -> int:
        n = 0
        for d, v in closes.dropna().items():
            cur = self.conn.execute("INSERT OR IGNORE INTO market_close VALUES (?, ?, ?)",
                                    (symbol, pd.Timestamp(d).date().isoformat(), float(v)))
            n += cur.rowcount
        self.conn.commit()
        return n

    def table(self, name: str) -> pd.DataFrame:
        if name not in ("earnings", "iv_snapshot", "news_items", "market_close"):
            raise ValueError(name)
        return pd.read_sql_query(f"SELECT * FROM {name}", self.conn)


def dumps(x) -> str:
    return json.dumps(x, default=str, sort_keys=True)

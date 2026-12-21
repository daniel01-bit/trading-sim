"""Forward record of the v3 rules in data/core.db.

`targets` is append-only: one row per rule and session, first write wins. `nav` is derived: each
run replays the recorded decisions through the backtest engine on fresh adjusted closes, so a
dividend or split never bends the curve and the paper result uses the same costs as the backtest.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

import pandas as pd

from trading_sim.core import engine as E
from trading_sim.core import rules as R

SPY_HOLD, EW70 = "spy_hold", "ew70"
BENCHMARKS = (SPY_HOLD, EW70)

SCHEMA = """
CREATE TABLE IF NOT EXISTS targets (
    rule        TEXT NOT NULL,
    as_of       TEXT NOT NULL,          -- session whose close the run saw
    decided_on  TEXT NOT NULL,          -- session the rule last made a decision
    weights     TEXT NOT NULL,          -- JSON {ticker: weight}; the rest is T-bills
    recorded_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (rule, as_of)
);
CREATE TABLE IF NOT EXISTS nav (
    rule TEXT NOT NULL,
    date TEXT NOT NULL,
    nav  REAL NOT NULL,                 -- 1.0 before the first trade
    PRIMARY KEY (rule, date)
);
"""


class CoreStore:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self.conn = sqlite3.connect(str(path))
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    def record(self, rule: str, as_of: date, decided_on: date, weights: dict[str, float]) -> bool:
        """True if the row is new. A repeat run never changes an earlier record."""
        w = {k: round(float(v), 12) for k, v in sorted(weights.items()) if v > 1e-9}
        cur = self.conn.execute("INSERT OR IGNORE INTO targets (rule, as_of, decided_on, weights) VALUES (?, ?, ?, ?)",
                                (rule, as_of.isoformat(), decided_on.isoformat(), json.dumps(w)))
        self.conn.commit()
        return cur.rowcount == 1

    def targets(self, rule: str | None = None) -> pd.DataFrame:
        """Columns rule, as_of, decided_on (dates), weights (dict); oldest first."""
        sql = "SELECT rule, as_of, decided_on, weights FROM targets"
        df = pd.read_sql_query(sql + (" WHERE rule = ?" if rule else "") + " ORDER BY as_of, rule", self.conn,
                               params=[rule] if rule else [])
        for c in ("as_of", "decided_on"):
            df[c] = pd.to_datetime(df[c]).dt.date
        df["weights"] = df["weights"].map(json.loads)
        return df

    def replace_nav(self, rule: str, nav: pd.Series) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM nav WHERE rule = ?", (rule,))
            self.conn.executemany("INSERT INTO nav (rule, date, nav) VALUES (?, ?, ?)",
                                  [(rule, d.date().isoformat(), float(v)) for d, v in nav.items()])

    def nav(self) -> pd.DataFrame:
        """Wide table: one column per rule, indexed by date."""
        df = pd.read_sql_query("SELECT rule, date, nav FROM nav", self.conn, parse_dates=["date"])
        return df.pivot(index="date", columns="rule", values="nav") if len(df) else pd.DataFrame()


def current_targets(name: str, closes: pd.DataFrame, cash: pd.Series, sector_of: dict[str, str]) -> tuple[date, dict]:
    """(decision date, weights) in force after the last close in `closes`."""
    if name == SPY_HOLD:
        return closes.index[-1].date(), {"SPY": 1.0}
    if name == EW70:
        ok = closes.notna() & closes.shift(R.YEAR).notna()
        d = R.month_ends(closes.index)[-1]
        names = list(ok.columns[ok.loc[d]])
        return d.date(), {t: 1.0 / len(names) for t in names}
    tg = R.targets(name, closes, cash, sector_of)
    return tg.index[-1].date(), tg.iloc[-1].to_dict()


def decisions(rows: pd.DataFrame) -> pd.DataFrame:
    """Recorded rows -> the target table the engine trades. The first record buys in; after that
    only a new decision trades, dated by the session at which the record was made."""
    rows = rows.sort_values("as_of")
    new = rows["decided_on"] != rows["decided_on"].shift()
    if rows["rule"].iloc[0] == SPY_HOLD:
        new = pd.Series([True] + [False] * (len(rows) - 1), index=rows.index)
    rows = rows[new]
    tg = pd.DataFrame(list(rows["weights"]), index=pd.DatetimeIndex(pd.to_datetime(rows["as_of"]))).fillna(0.0)
    return tg.div(tg.sum(axis=1).clip(lower=1.0), axis=0)  # stored weights are rounded and can sum to a hair over 1


def mark(store: CoreStore, rule: str, closes: pd.DataFrame, cash: pd.Series) -> int:
    """Recompute a rule's paper equity from its records. Returns the number of sessions."""
    rows = store.targets(rule)
    if rows.empty:
        return 0
    tg = decisions(rows)
    if tg.index[0] >= closes.index[-1]:
        return 0  # the first trade happens at the next close
    if tg.shape[1] == 0:  # everything in T-bills so far
        tg["SPY"] = 0.0
    res = E.simulate(tg, closes, cash)
    store.replace_nav(rule, (1.0 + res.returns).cumprod())
    return len(res.returns)


def run(store: CoreStore, etf: pd.DataFrame | None, stocks: pd.DataFrame | None, cash: pd.Series, as_of: date,
        sector_of: dict[str, str]) -> list[str]:
    """Record and mark every rule whose prices are complete. Returns log lines; a line that starts
    with '!' is a failure."""
    out = []
    both = pd.concat([x for x in (etf, stocks) if x is not None], axis=1)
    for name in (*R.RULES, *BENCHMARKS):
        px = stocks if name in (*R.STOCK_RULES, EW70) else etf
        if px is None:
            out.append(f"! {name}: prices incomplete, nothing recorded for {as_of}")
            continue
        try:
            decided, w = current_targets(name, px, cash.reindex(px.index).fillna(0.0), sector_of)
            new = store.record(name, as_of, decided, w)
            n = mark(store, name, both, cash)
            held = ", ".join(f"{k} {v:.0%}" for k, v in sorted(w.items(), key=lambda x: -x[1])[:10] if v > 0) or "T-bills"
            out.append(f"{name:12s} {'recorded' if new else 'already there'}, decided {decided}, {n} sessions marked: {held}")
        except Exception as exc:
            out.append(f"! {name}: {type(exc).__name__}: {exc}")
    return out

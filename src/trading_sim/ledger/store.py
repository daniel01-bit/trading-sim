"""SQLite ledger: every signal from every source, and its outcome once the horizon has passed."""

from __future__ import annotations

import json
import sqlite3

import pandas as pd
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from trading_sim.evaluation.scoring import Outcome
from trading_sim.signals.schema import Direction, Signal, Source

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker       TEXT    NOT NULL,
    as_of        TEXT    NOT NULL,
    source       TEXT    NOT NULL,
    horizon_days INTEGER NOT NULL,
    prob_up      REAL    NOT NULL,
    confidence   REAL    NOT NULL,
    direction    TEXT    NOT NULL,
    meta_json    TEXT    NOT NULL DEFAULT '{}',
    UNIQUE (ticker, as_of, source, horizon_days)
);
CREATE TABLE IF NOT EXISTS outcomes (
    signal_id       INTEGER PRIMARY KEY REFERENCES signals(id),
    realized_return REAL    NOT NULL,
    spy_return      REAL    NOT NULL,
    up              INTEGER NOT NULL,
    brier           REAL    NOT NULL,
    hit             INTEGER,
    excess_return   REAL    NOT NULL,
    scored_at       TEXT    NOT NULL DEFAULT (datetime('now'))
);
-- bug fix 2026-12-24: an outcome scored before its exit bar was final is moved here (whole old
-- row as JSON) and scored again on the final bar. Kept for audit; never deleted.
CREATE TABLE IF NOT EXISTS outcomes_superseded (
    signal_id     INTEGER NOT NULL REFERENCES signals(id),
    reason        TEXT    NOT NULL,
    old_row_json  TEXT    NOT NULL,
    superseded_at TEXT    NOT NULL DEFAULT (datetime('now'))
);
-- v2 (2026-12-13): the simulated result of each quant_5d trade plan with action "buy"
CREATE TABLE IF NOT EXISTS trade_results (
    signal_id   INTEGER PRIMARY KEY REFERENCES signals(id),
    entry_date  TEXT NOT NULL,
    entry_px    REAL NOT NULL,
    exit_date   TEXT NOT NULL,
    exit_px     REAL NOT NULL,
    exit_reason TEXT NOT NULL,
    ret         REAL NOT NULL,
    r_multiple  REAL,
    spy_ret     REAL,
    hold_days   INTEGER NOT NULL,
    mfe         REAL,
    mae         REAL,
    scored_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

# Columns added 2026-12-01 (next-open entry, SPY-relative scoring). Added with ALTER TABLE so
# ledgers created before then keep working.
OUTCOME_EXTRA_COLUMNS = {
    "beat_spy": "INTEGER",
    "brier_vs_spy": "REAL",
    "hit_vs_spy": "INTEGER",
    "cc_return": "REAL",
    "spy_cc_return": "REAL",
}

# Bug fix 2026-12-13: DOWN-signal excess was measured against long SPY. On first open after the
# fix, the old values move to excess_return_v1 and DOWN rows are re-scored against short SPY:
# new = (-r - cost) + spy = old + 2 * spy_return. UP and FLAT rows are unchanged.
EXCESS_V1_COLUMN = "excess_return_v1"


@dataclass(frozen=True)
class SourceStats:
    source: Source
    n_signals: int
    n_scored: int
    brier: float | None        # mean; lower is better, 0.25 = coin flip
    hit_rate: float | None     # over non-FLAT scored signals
    mean_excess: float | None  # over non-FLAT scored signals, after cost, vs SPY


class Ledger:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        have = {r["name"] for r in self.conn.execute("PRAGMA table_info(outcomes)")}
        for col, typ in OUTCOME_EXTRA_COLUMNS.items():
            if col not in have:
                self.conn.execute(f"ALTER TABLE outcomes ADD COLUMN {col} {typ}")
        if EXCESS_V1_COLUMN not in have:
            self.conn.execute(f"ALTER TABLE outcomes ADD COLUMN {EXCESS_V1_COLUMN} REAL")
            self.conn.execute(f"UPDATE outcomes SET {EXCESS_V1_COLUMN} = excess_return")
            self.conn.execute(
                "UPDATE outcomes SET excess_return = excess_return + 2 * spy_return"
                " WHERE signal_id IN (SELECT id FROM signals WHERE direction = ?)", (Direction.DOWN.value,))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def record(self, signal: Signal) -> int:
        """Insert a signal; a repeat for the same ticker/date/source/horizon is ignored.

        Returns the signal's id. First write wins, so a re-run cannot overwrite a forecast
        after the fact.
        """
        self.conn.execute(
            "INSERT OR IGNORE INTO signals (ticker, as_of, source, horizon_days, prob_up, confidence,"
            " direction, meta_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                signal.ticker,
                signal.as_of.isoformat(),
                signal.source.value,
                signal.horizon_days,
                signal.prob_up,
                signal.confidence,
                signal.direction.value,
                json.dumps(signal.meta, sort_keys=True, default=str),
            ),
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT id FROM signals WHERE ticker=? AND as_of=? AND source=? AND horizon_days=?",
            (signal.ticker, signal.as_of.isoformat(), signal.source.value, signal.horizon_days),
        ).fetchone()
        return int(row["id"])

    def unscored(self) -> list[tuple[int, Signal]]:
        rows = self.conn.execute(
            "SELECT s.* FROM signals s LEFT JOIN outcomes o ON o.signal_id = s.id"
            " WHERE o.signal_id IS NULL ORDER BY s.as_of, s.id"
        ).fetchall()
        return [(int(r["id"]), _row_to_signal(r)) for r in rows]

    def record_outcome(self, signal_id: int, outcome: Outcome) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO outcomes (signal_id, realized_return, spy_return, up, brier, hit,"
            " excess_return, beat_spy, brier_vs_spy, hit_vs_spy, cc_return, spy_cc_return, excess_return_v1)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                signal_id,
                outcome.realized_return,
                outcome.spy_return,
                int(outcome.up),
                outcome.brier,
                None if outcome.hit is None else int(outcome.hit),
                outcome.excess_return,
                None if outcome.beat_spy is None else int(outcome.beat_spy),
                outcome.brier_vs_spy,
                None if outcome.hit_vs_spy is None else int(outcome.hit_vs_spy),
                outcome.cc_return,
                outcome.spy_cc_return,
                outcome.excess_return_v1,
            ),
        )
        self.conn.commit()

    def supersede_outcome(self, signal_id: int, reason: str) -> bool:
        """Move an outcome to outcomes_superseded (old row kept as JSON) so it can be scored
        again. Returns False if the signal had no outcome."""
        row = self.conn.execute("SELECT * FROM outcomes WHERE signal_id = ?", (signal_id,)).fetchone()
        if row is None:
            return False
        self.conn.execute("INSERT INTO outcomes_superseded (signal_id, reason, old_row_json) VALUES (?, ?, ?)",
                          (signal_id, reason, json.dumps(dict(row), sort_keys=True, default=str)))
        self.conn.execute("DELETE FROM outcomes WHERE signal_id = ?", (signal_id,))
        self.conn.commit()
        return True

    def list_superseded(self) -> pd.DataFrame:
        """Columns: signal_id, reason, superseded_at, old (dict of the replaced outcome row)."""
        df = pd.read_sql_query("SELECT signal_id, reason, superseded_at, old_row_json FROM outcomes_superseded"
                               " ORDER BY superseded_at, signal_id", self.conn)
        df["old"] = df.pop("old_row_json").map(json.loads)
        return df

    def stats(self, source: Source) -> SourceStats:
        n_signals = self.conn.execute(
            "SELECT COUNT(*) FROM signals WHERE source=?", (source.value,)
        ).fetchone()[0]
        r = self.conn.execute(
            "SELECT COUNT(*) AS n, AVG(o.brier) AS brier FROM outcomes o"
            " JOIN signals s ON s.id = o.signal_id WHERE s.source=?",
            (source.value,),
        ).fetchone()
        active = self.conn.execute(
            "SELECT AVG(o.hit) AS hit_rate, AVG(o.excess_return) AS excess FROM outcomes o"
            " JOIN signals s ON s.id = o.signal_id WHERE s.source=? AND s.direction != ?",
            (source.value, Direction.FLAT.value),
        ).fetchone()
        return SourceStats(
            source=source,
            n_signals=int(n_signals),
            n_scored=int(r["n"]),
            brier=r["brier"],
            hit_rate=active["hit_rate"],
            mean_excess=active["excess"],
        )


    # ---- read-only API for the dashboard -------------------------------------------------

    def list_signals(
        self, start: date | None = None, end: date | None = None, source: Source | None = None
    ) -> pd.DataFrame:
        """Columns: id, ticker, as_of (date), source, horizon_days, direction, prob_up, confidence,
        meta (dict)."""
        sql = ("SELECT id, ticker, as_of, source, horizon_days, direction, prob_up, confidence, meta_json"
               " FROM signals WHERE 1=1")
        args: list = []
        if start is not None:
            sql += " AND as_of >= ?"
            args.append(start.isoformat())
        if end is not None:
            sql += " AND as_of <= ?"
            args.append(end.isoformat())
        if source is not None:
            sql += " AND source = ?"
            args.append(Source(source).value)
        df = pd.read_sql_query(sql + " ORDER BY as_of, id", self.conn, params=args)
        df["as_of"] = pd.to_datetime(df["as_of"]).dt.date
        df["meta"] = df.pop("meta_json").map(json.loads)
        return df

    def list_outcomes(self) -> pd.DataFrame:
        """Columns: signal_id, ticker, as_of, source, horizon_days, direction, prob_up,
        realized_return, spy_return, excess_return, up, hit (nullable), brier, beat_spy,
        brier_vs_spy, hit_vs_spy (nullable), cc_return, spy_cc_return, scored_at, excess_return_v1.

        excess_return compares a DOWN signal with short SPY (bug fix 2026-12-13);
        excess_return_v1 keeps the old value (vs long SPY) for audit.

        realized_return / spy_return run from the next open to the horizon close (tradable);
        cc_return / spy_cc_return run close to close (secondary)."""
        df = pd.read_sql_query(
            "SELECT o.signal_id, s.ticker, s.as_of, s.source, s.horizon_days, s.direction, s.prob_up,"
            " o.realized_return, o.spy_return, o.excess_return, o.up, o.hit, o.brier, o.beat_spy,"
            " o.brier_vs_spy, o.hit_vs_spy, o.cc_return, o.spy_cc_return, o.scored_at, o.excess_return_v1"
            " FROM outcomes o JOIN signals s ON s.id = o.signal_id ORDER BY s.as_of, o.signal_id",
            self.conn,
        )
        df["as_of"] = pd.to_datetime(df["as_of"]).dt.date
        return df

    # ---- v2 trade results ------------------------------------------------------------------

    def record_trade_result(self, signal_id: int, res: dict) -> None:
        """First write wins. `res` holds the trade_results columns (see v2.trades.TradeResult)."""
        self.conn.execute(
            "INSERT OR IGNORE INTO trade_results (signal_id, entry_date, entry_px, exit_date, exit_px,"
            " exit_reason, ret, r_multiple, spy_ret, hold_days, mfe, mae) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (signal_id, res["entry_date"], res["entry_px"], res["exit_date"], res["exit_px"], res["exit_reason"],
             res["ret"], res.get("r_multiple"), res.get("spy_ret"), res["hold_days"], res.get("mfe"), res.get("mae")),
        )
        self.conn.commit()

    def list_trade_results(self) -> pd.DataFrame:
        """Columns: signal_id, ticker, as_of, source, prob_up, entry_date, entry_px, exit_date,
        exit_px, exit_reason (target|stop|trail|time|flip), ret (after cost), r_multiple, spy_ret,
        hold_days, mfe, mae (both in ATR), scored_at, selected (bool: the plan was picked for the
        10-position book; every other row is a simulated plan nobody "bought") and size_pct."""
        df = pd.read_sql_query(
            "SELECT t.signal_id, s.ticker, s.as_of, s.source, s.prob_up, t.entry_date, t.entry_px, t.exit_date,"
            " t.exit_px, t.exit_reason, t.ret, t.r_multiple, t.spy_ret, t.hold_days, t.mfe, t.mae, t.scored_at, s.meta_json"
            " FROM trade_results t JOIN signals s ON s.id = t.signal_id ORDER BY s.as_of, t.signal_id",
            self.conn,
        )
        df["as_of"] = pd.to_datetime(df["as_of"]).dt.date
        plans = [(json.loads(m).get("plan") or {}) for m in df.pop("meta_json")]
        df["selected"] = pd.Series([bool(p.get("selected")) for p in plans], index=df.index, dtype=bool)
        df["size_pct"] = pd.Series([p.get("size_pct") for p in plans], index=df.index, dtype=float)
        return df


def _row_to_signal(r: sqlite3.Row) -> Signal:
    return Signal(
        ticker=r["ticker"],
        as_of=date.fromisoformat(r["as_of"]),
        source=Source(r["source"]),
        prob_up=r["prob_up"],
        confidence=r["confidence"],
        horizon_days=r["horizon_days"],
        direction=Direction(r["direction"]),
        meta=json.loads(r["meta_json"]),
    )

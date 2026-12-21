"""Guard before the daily commit: the collected history may only grow.

Compares each database in the working copy with the last committed version. Exits 1 (so the
workflow does not push) if a table lost rows, disappeared, or a file no longer opens.

Usage: python scripts/check_store.py <checkout of collected-data>
"""

from __future__ import annotations

import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

# append-only tables; the price cache and core.db's nav are rebuilt by design
TABLES = {
    "data/ledger.db": ("signals", "outcomes", "trade_results"),
    "data/aux.db": ("earnings", "iv_snapshot", "news_items", "market_close"),
    "data/core.db": ("targets",),
}


def counts(path: Path, tables: tuple[str, ...]) -> dict[str, int | None]:
    con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("quick_check failed")
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] if t in have else None for t in tables}
    finally:
        con.close()


def compare(old: dict[str, int | None], new: dict[str, int | None]) -> list[str]:
    return [f"{t}: {n} rows -> {new.get(t)}" for t, n in old.items() if n is not None and (new.get(t) is None or new[t] < n)]


def main(store: str) -> int:
    root, bad = Path(store), []
    for rel, tables in TABLES.items():
        old = subprocess.run(["git", "-C", str(root), "show", f"HEAD:{rel}"], capture_output=True)
        if old.returncode != 0:
            continue  # not committed yet
        with tempfile.TemporaryDirectory() as tmp:
            prev = Path(tmp) / "old.db"
            prev.write_bytes(old.stdout)
            before = counts(prev, tables)
        try:
            after = counts(root / rel, tables)
        except sqlite3.Error as exc:
            bad.append(f"{rel}: cannot be read ({exc})")
            continue
        bad += [f"{rel} {x}" for x in compare(before, after)]
        print(rel, {t: f"{before[t]} -> {after[t]}" for t in tables})
    for x in bad:
        print(f"::error::history would shrink, not saving: {x}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

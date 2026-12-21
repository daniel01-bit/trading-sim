"""Daily step for the v3 core rules: record each rule's target weights and mark the paper
portfolios (data/core.db). Own workflow step and own database, so it can never cost the ledger a day.

Usage: python scripts/daily_core.py [--db data/core.db]
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=str(Path(os.getenv("TRADING_SIM_DATA_DIR", str(ROOT / "data"))) / "core.db"))
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    import pandas as pd

    from trading_sim.core import engine as E
    from trading_sim.core import rules as R
    from trading_sim.core.data import IRX, fetch_closes
    from trading_sim.core.live import CoreStore, run
    from trading_sim.v2 import universe as U

    sys.path.insert(0, str(ROOT / "scripts"))
    from daily_run import last_completed_session

    as_of = last_completed_session(fetch_closes(["SPY"]).index)
    etf = fetch_closes([*R.ETFS, IRX], want=as_of)
    etf = etf[etf["SPY"].notna()]
    ts = pd.Timestamp(as_of)
    cash = E.cash_returns(etf[IRX].dropna(), etf.index)

    def complete(df, label):
        """df cut at as_of, or None when a name has no close that day (a rank needs every name)."""
        df = df[df.index <= ts]
        gaps = list(df.columns[df.iloc[-1].isna()]) if len(df) and df.index[-1] == ts else list(df.columns)
        if gaps:
            print(f"::warning::core: no {as_of} close for {label} {gaps}")
            return None
        return df

    try:
        stocks = complete(fetch_closes(U.all_tickers(), start="2014-01-01", want=as_of), "stocks")
    except Exception as exc:
        print(f"::warning::core: stock prices failed: {exc}")
        stocks = None
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    store = CoreStore(args.db)
    try:
        lines = run(store, complete(etf.drop(columns=IRX), "ETFs"), stocks, cash, as_of, U.SECTOR_ETF)
    finally:
        store.close()
    print(f"core as_of {as_of} (run {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)")
    print("\n".join(lines))
    return 1 if any(x.startswith("!") for x in lines) else 0


if __name__ == "__main__":
    sys.exit(main())

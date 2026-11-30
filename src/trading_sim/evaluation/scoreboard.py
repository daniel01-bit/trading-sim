"""Per-source summary of scored signals (input: `Ledger.list_outcomes()`)."""

from __future__ import annotations

import pandas as pd

from trading_sim.signals.schema import Direction

COLUMNS = ["source", "n", "brier", "hit_rate", "mean_excess"]


def scoreboard(outcomes: pd.DataFrame) -> pd.DataFrame:
    """Columns: source, n, brier (mean; 0.25 = coin flip), hit_rate and mean_excess
    (both over non-FLAT signals only)."""
    if outcomes.empty:
        return pd.DataFrame(columns=COLUMNS)
    rows = []
    for source, g in outcomes.groupby("source", sort=True):
        active = g[g["direction"] != Direction.FLAT.value]
        rows.append({
            "source": source,
            "n": len(g),
            "brier": g["brier"].mean(),
            "hit_rate": active["hit"].astype(float).mean() if len(active) else float("nan"),
            "mean_excess": active["excess_return"].mean() if len(active) else float("nan"),
        })
    return pd.DataFrame(rows, columns=COLUMNS)

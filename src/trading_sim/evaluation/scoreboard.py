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


# ---- uncertainty ---------------------------------------------------------------------------
#
# Signals made on the same day (or within one 5-day horizon) are not independent: large US
# stocks move with the market. So the interval resamples whole blocks of consecutive signal
# dates (a circular block bootstrap), not single rows.

import numpy as np  # noqa: E402

CI_COLUMNS = [
    "source", "n", "n_dates",
    "brier", "brier_lo", "brier_hi",
    "hit_rate", "hit_rate_lo", "hit_rate_hi",
    "mean_excess", "mean_excess_lo", "mean_excess_hi",
    "brier_vs_spy", "brier_vs_spy_lo", "brier_vs_spy_hi",
    "hit_vs_spy", "hit_vs_spy_lo", "hit_vs_spy_hi",
]


def _metrics(g: pd.DataFrame) -> dict[str, float]:
    active = g[g["direction"] != Direction.FLAT.value]
    out = {
        "brier": g["brier"].mean(),
        "hit_rate": active["hit"].astype(float).mean() if len(active) else np.nan,
        "mean_excess": active["excess_return"].mean() if len(active) else np.nan,
        "brier_vs_spy": np.nan,
        "hit_vs_spy": np.nan,
    }
    if "brier_vs_spy" in g:
        out["brier_vs_spy"] = pd.to_numeric(g["brier_vs_spy"], errors="coerce").mean()
        out["hit_vs_spy"] = pd.to_numeric(active["hit_vs_spy"], errors="coerce").mean() if len(active) else np.nan
    return out


def block_bootstrap(
    g: pd.DataFrame, block_days: int = 5, n_boot: int = 2000, alpha: float = 0.05, seed: int = 0
) -> dict[str, tuple[float, float]]:
    """(lo, hi) percentile interval per metric, resampling blocks of `block_days` consecutive
    signal dates. Deterministic for a given seed."""
    dates = np.array(sorted(g["as_of"].unique()))
    k = len(dates)
    names = ["brier", "hit_rate", "mean_excess", "brier_vs_spy", "hit_vs_spy"]
    if k < 2:
        return {m: (np.nan, np.nan) for m in names}
    by_date = {d: grp for d, grp in g.groupby("as_of")}
    b = max(1, min(block_days, k))
    n_blocks = int(np.ceil(k / b))
    rng = np.random.default_rng(seed)
    draws = {m: [] for m in names}
    for _ in range(n_boot):
        starts = rng.integers(0, k, n_blocks)
        picked = [dates[(s + j) % k] for s in starts for j in range(b)][:k]
        sample = pd.concat([by_date[d] for d in picked], ignore_index=True)
        for m, v in _metrics(sample).items():
            draws[m].append(v)
    out = {}
    for m in names:
        arr = np.asarray(draws[m], dtype=float)
        arr = arr[~np.isnan(arr)]
        out[m] = (
            (float(np.quantile(arr, alpha / 2)), float(np.quantile(arr, 1 - alpha / 2))) if len(arr) else (np.nan, np.nan)
        )
    return out


def scoreboard_ci(outcomes: pd.DataFrame, block_days: int = 5, n_boot: int = 2000, seed: int = 0) -> pd.DataFrame:
    """Like `scoreboard`, plus the SPY-relative metrics and a 95% block-bootstrap interval for
    each (columns *_lo / *_hi). This is what the step-4 report quotes."""
    if outcomes.empty:
        return pd.DataFrame(columns=CI_COLUMNS)
    rows = []
    for source, g in outcomes.groupby("source", sort=True):
        point = _metrics(g)
        ci = block_bootstrap(g, block_days=block_days, n_boot=n_boot, seed=seed)
        row = {"source": source, "n": len(g), "n_dates": g["as_of"].nunique()}
        for m, v in point.items():
            row[m], row[f"{m}_lo"], row[f"{m}_hi"] = v, *ci[m]
        rows.append(row)
    return pd.DataFrame(rows, columns=CI_COLUMNS)

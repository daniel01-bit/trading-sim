"""Fast scoreboard with intervals for the Scores tab.

Same numbers as `trading_sim.evaluation.scoreboard.scoreboard_ci` (same metrics, same circular block bootstrap
over signal dates, same random draws for a given seed; tests/app/test_scores.py checks they match), but it sums
each metric per date once and resamples those sums, so 2,000 draws take well under a second instead of ~30 s.

Also gives an interval for "Brier lower than a baseline" on matched (ticker, date) pairs, so that criterion can be
judged on its whole interval like the others.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

CI_COLUMNS = [  # same as trading_sim.evaluation.scoreboard.CI_COLUMNS (tests check they match)
    "source", "n", "n_dates",
    "brier", "brier_lo", "brier_hi",
    "hit_rate", "hit_rate_lo", "hit_rate_hi",
    "mean_excess", "mean_excess_lo", "mean_excess_hi",
    "brier_vs_spy", "brier_vs_spy_lo", "brier_vs_spy_hi",
    "hit_vs_spy", "hit_vs_spy_lo", "hit_vs_spy_hi",
]

# metric -> (outcome column, over non-FLAT signals only?)
METRICS = {
    "brier": ("brier", False),
    "hit_rate": ("hit", True),
    "mean_excess": ("excess_return", True),
    "brier_vs_spy": ("brier_vs_spy", False),
    "hit_vs_spy": ("hit_vs_spy", True),
}


def _per_date(g: pd.DataFrame, metrics: dict[str, tuple[str, bool]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sorted dates, and per date the sum and count of each metric's non-missing values."""
    dates = np.array(sorted(g["as_of"].unique()))
    active = (g["direction"] != "flat") if "direction" in g else pd.Series(True, index=g.index)
    sums = np.zeros((len(dates), len(metrics)))
    counts = np.zeros((len(dates), len(metrics)))
    for j, (col, only_active) in enumerate(metrics.values()):
        if col not in g:
            continue
        v = pd.to_numeric(g[col].astype(object).where(g[col].notna(), np.nan), errors="coerce").astype(float)
        ok = v.notna() & (active if only_active else True)
        agg = pd.DataFrame({"as_of": g["as_of"], "s": v.where(ok, 0.0), "c": ok.astype(float)}).groupby("as_of").sum()
        agg = agg.reindex(dates).fillna(0.0)
        sums[:, j], counts[:, j] = agg["s"].to_numpy(), agg["c"].to_numpy()
    return dates, sums, counts


def _ratio(s: np.ndarray, c: np.ndarray) -> np.ndarray:
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(c > 0, s / np.where(c > 0, c, 1), np.nan)


def _bootstrap(sums: np.ndarray, counts: np.ndarray, block_days: int, n_boot: int, alpha: float,
               seed: int) -> list[tuple[float, float]]:
    k = len(sums)
    m = sums.shape[1]
    if k < 2:
        return [(np.nan, np.nan)] * m
    b = max(1, min(block_days, k))
    n_blocks = int(np.ceil(k / b))
    rng = np.random.default_rng(seed)
    offs = np.arange(b)
    draws = np.empty((n_boot, m))
    for i in range(n_boot):  # one rng call per draw, exactly like scoreboard.block_bootstrap
        starts = rng.integers(0, k, n_blocks)
        picked = ((starts[:, None] + offs) % k).ravel()[:k]
        draws[i] = _ratio(sums[picked].sum(0), counts[picked].sum(0))
    out = []
    for j in range(m):
        arr = draws[:, j][~np.isnan(draws[:, j])]
        out.append((float(np.quantile(arr, alpha / 2)), float(np.quantile(arr, 1 - alpha / 2)))
                   if len(arr) else (np.nan, np.nan))
    return out


def scoreboard_ci_fast(outcomes: pd.DataFrame, block_days: int = 5, n_boot: int = 2000, alpha: float = 0.05,
                       seed: int = 0) -> pd.DataFrame:
    """Same columns and values as scoreboard.scoreboard_ci."""
    if outcomes.empty:
        return pd.DataFrame(columns=CI_COLUMNS)
    rows = []
    for source, g in outcomes.groupby("source", sort=True):
        dates, s, c = _per_date(g, METRICS)
        point = _ratio(s.sum(0), c.sum(0))
        ci = _bootstrap(s, c, block_days, n_boot, alpha, seed)
        row = {"source": source, "n": len(g), "n_dates": len(dates)}
        for j, name in enumerate(METRICS):
            row[name], row[f"{name}_lo"], row[f"{name}_hi"] = float(point[j]), *ci[j]
        rows.append(row)
    return pd.DataFrame(rows, columns=CI_COLUMNS)


def brier_gap_ci(outcomes: pd.DataFrame, baselines: pd.DataFrame, source: str, baseline: str,
                 block_days: int = 5, n_boot: int = 2000, alpha: float = 0.05, seed: int = 0) -> dict | None:
    """Mean of (source Brier - baseline Brier) on matched (ticker, as_of) pairs, with a block-bootstrap interval.
    Below 0 = the source is better. None when there are no matched pairs."""
    src = outcomes[outcomes["source"] == source][["ticker", "as_of", "brier"]]
    base = baselines[baselines["source"] == baseline][["ticker", "as_of", "brier"]]
    m = src.merge(base, on=["ticker", "as_of"], suffixes=("", "_b"))
    if m.empty:
        return None
    m = m.assign(gap=m["brier"] - m["brier_b"])
    _, s, c = _per_date(m, {"gap": ("gap", False)})
    (lo, hi), = _bootstrap(s, c, block_days, n_boot, alpha, seed)
    return {"gap": float(_ratio(s.sum(0), c.sum(0))[0]), "lo": lo, "hi": hi, "n": len(m)}


@st.cache_data(ttl=3600, show_spinner=False)
def cached_scores(outcomes: pd.DataFrame, baselines: pd.DataFrame | None, sources: tuple[str, ...]):
    """(scoreboard with intervals, {source: {baseline: gap dict | None}}) for the Scores tab."""
    sb = scoreboard_ci_fast(outcomes)
    gaps = {}
    for s in sources:
        gaps[s] = {b: (brier_gap_ci(outcomes, baselines, s, b) if baselines is not None and not baselines.empty
                       else None) for b in ("random", "always_up")}
    return sb, gaps

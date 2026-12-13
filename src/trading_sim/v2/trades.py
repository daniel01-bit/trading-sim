"""Trade-level scoring: triple barrier (target / stop / time), R multiples, equity, drawdown,
and cross-sectional measures (rank IC, top-vs-bottom).

Conventions (fixed 2026-12-13):
- Entry at the open of the session after the signal's as_of (as in the ledger).
- Each later session: if the open gaps through the stop or the target, exit at the open.
  Otherwise, if the low touches the stop, exit at the stop; if the high touches the target,
  exit at the target; if both on the same day, assume the stop (conservative).
- Trailing: once the high has reached entry + trail_after_atr * ATR, the stop moves up to entry
  (break-even). Only checked from the next session, so a same-day round trip still counts as
  the original stop.
- Time stop: exit at the close of session `max_hold` (counting the entry session as 1).
- Flip: if `flip_dates` holds a date inside the trade, exit at the next session's open.
- R = (exit - entry) / (entry - initial stop), after ROUND_TRIP_COST.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

ROUND_TRIP_COST = 0.002  # 0.1% commission + 0.05% slippage each side (v2 is stricter than v1)


@dataclass(frozen=True)
class TradeResult:
    entry_date: pd.Timestamp
    entry_px: float
    exit_date: pd.Timestamp
    exit_px: float
    exit_reason: str          # target | stop | trail | time | flip
    ret: float                # after cost
    r_multiple: float
    hold_days: int
    mfe: float                # max favourable excursion, in ATR
    mae: float                # max adverse excursion, in ATR (positive number)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["entry_date"] = str(self.entry_date.date())
        d["exit_date"] = str(self.exit_date.date())
        return d


def simulate_trade(
    ohlc: pd.DataFrame,
    as_of: pd.Timestamp,
    *,
    atr: float,
    target_atr: float,
    stop_atr: float,
    max_hold: int,
    trail_after_atr: float | None = 1.0,
    flip_dates: set[pd.Timestamp] | None = None,
    cost: float = ROUND_TRIP_COST,
) -> TradeResult | None:
    """Long trade from the open after `as_of`. None if the trade is not finished in the data
    (still open) or there is no next session."""
    idx = ohlc.index
    pos = int(idx.searchsorted(as_of, side="right"))
    if pos >= len(idx) or not np.isfinite(atr) or atr <= 0:
        return None
    o, h, lo, c = (ohlc[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    entry = o[pos]
    if not np.isfinite(entry) or entry <= 0:
        return None
    stop0 = entry - stop_atr * atr
    target = entry + target_atr * atr
    stop = stop0
    hi_seen, lo_seen = entry, entry
    flips = flip_dates or set()
    exit_px = reason = None
    j = pos
    for k in range(max_hold):
        j = pos + k
        if j >= len(idx):
            return None
        if k > 0:
            if o[j] <= stop:
                exit_px, reason = o[j], ("trail" if stop > stop0 else "stop")
            elif o[j] >= target:
                exit_px, reason = o[j], "target"
            elif idx[j - 1] in flips:
                exit_px, reason = o[j], "flip"
        if exit_px is None:
            hit_stop, hit_tgt = lo[j] <= stop, h[j] >= target
            hi_seen, lo_seen = max(hi_seen, h[j]), min(lo_seen, lo[j])
            if hit_stop:
                exit_px, reason = stop, ("trail" if stop > stop0 else "stop")
            elif hit_tgt:
                exit_px, reason = target, "target"
        else:
            hi_seen, lo_seen = max(hi_seen, o[j]), min(lo_seen, o[j])
        if exit_px is not None:
            break
        if trail_after_atr is not None and hi_seen >= entry + trail_after_atr * atr:
            stop = max(stop, entry)
    if exit_px is None:
        exit_px, reason = c[j], "time"
    ret = exit_px / entry - 1.0 - cost
    risk = (entry - stop0) / entry
    return TradeResult(
        entry_date=idx[pos], entry_px=float(entry), exit_date=idx[j], exit_px=float(exit_px),
        exit_reason=reason, ret=float(ret), r_multiple=float(ret / risk) if risk > 0 else float("nan"),
        hold_days=int(j - pos + 1), mfe=float((hi_seen - entry) / atr), mae=float((entry - lo_seen) / atr),
    )


# ---- summaries ---------------------------------------------------------------------------


def trade_summary(trades: pd.DataFrame) -> dict:
    """Expectancy in R, win rate, average hold, exit mix. `trades` has TradeResult columns."""
    if trades.empty:
        return {"n": 0}
    out = {
        "n": int(len(trades)),
        "expectancy_r": float(trades["r_multiple"].mean()),
        "mean_ret": float(trades["ret"].mean()),
        "win_rate": float((trades["ret"] > 0).mean()),
        "avg_hold_days": float(trades["hold_days"].mean()),
        "profit_factor": float(trades.loc[trades["ret"] > 0, "ret"].sum() / max(1e-12, -trades.loc[trades["ret"] <= 0, "ret"].sum())),
    }
    for r, n in trades["exit_reason"].value_counts().items():
        out[f"exit_{r}"] = int(n)
    return out


def equity_curve(daily_returns: pd.Series, start: float = 1.0) -> pd.DataFrame:
    """Columns equity and drawdown (<= 0) from a daily return series."""
    eq = start * (1.0 + daily_returns.fillna(0.0)).cumprod()
    dd = eq / eq.cummax() - 1.0
    return pd.DataFrame({"equity": eq, "drawdown": dd})


def max_drawdown(daily_returns: pd.Series) -> float:
    return float(equity_curve(daily_returns)["drawdown"].min()) if len(daily_returns) else float("nan")


def cagr(daily_returns: pd.Series) -> float:
    r = daily_returns.dropna()
    if r.empty:
        return float("nan")
    years = len(r) / 252.0
    return float((1 + r).prod() ** (1 / years) - 1) if years > 0 else float("nan")


def rank_ic_by_date(df: pd.DataFrame, prob: str = "prob_up", ret: str = "realized_return", min_n: int = 10) -> pd.Series:
    """Spearman correlation between prob and realized return across tickers, per as_of."""
    out = {}
    for d, g in df.groupby("as_of"):
        g = g[[prob, ret]].dropna()
        if len(g) < min_n or g[prob].nunique() < 2:
            continue
        out[d] = float(g[prob].rank().corr(g[ret].rank()))
    return pd.Series(out, dtype=float).sort_index()


def quintile_spread_by_date(df: pd.DataFrame, prob: str = "prob_up", ret: str = "realized_return",
                            min_n: int = 10) -> pd.DataFrame:
    """Per as_of: mean return of the top and bottom fifth by prob, and of all names."""
    rows = []
    for d, g in df.groupby("as_of"):
        g = g[[prob, ret]].dropna()
        if len(g) < min_n or g[prob].nunique() < 2:
            continue
        k = max(1, len(g) // 5)
        s = g.sort_values(prob)
        rows.append({"as_of": d, "top": s[ret].iloc[-k:].mean(), "bottom": s[ret].iloc[:k].mean(), "all": g[ret].mean()})
    return pd.DataFrame(rows).set_index("as_of") if rows else pd.DataFrame(columns=["top", "bottom", "all"])


def block_bootstrap_mean(x: pd.Series, block: int = 5, n_boot: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    """(mean, lo, hi) 95% circular block bootstrap of a date-ordered series."""
    v = x.dropna().to_numpy(dtype=float)
    k = len(v)
    if k < 2:
        return (float(v.mean()) if k else float("nan"), float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    b = max(1, min(block, k))
    nb = int(np.ceil(k / b))
    starts = rng.integers(0, k, (n_boot, nb))
    idx = (starts[:, :, None] + np.arange(b)[None, None, :]).reshape(n_boot, -1)[:, :k] % k
    means = v[idx].mean(axis=1)
    return float(v.mean()), float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def bootstrap_p_positive(x: pd.Series, block: int = 10, n_boot: int = 2000, seed: int = 1) -> float:
    """One-sided p-value for H0: mean <= 0, from a centered circular block bootstrap of a
    date-ordered series (share of resampled means, shifted to mean 0, at or above the observed
    mean)."""
    v = x.dropna().to_numpy(dtype=float)
    k = len(v)
    if k < 2:
        return float("nan")
    rng = np.random.default_rng(seed)
    b = max(1, min(block, k))
    nb = int(np.ceil(k / b))
    starts = rng.integers(0, k, (n_boot, nb))
    idx = (starts[:, :, None] + np.arange(b)[None, None, :]).reshape(n_boot, -1)[:, :k] % k
    m = v.mean()
    centered = v[idx].mean(axis=1) - m
    return float((1 + np.sum(centered >= m)) / (n_boot + 1))


def holm(pvals: dict[str, float], m: int | None = None) -> dict[str, float]:
    """Holm step-down adjusted p-values. `m` >= len(pvals) counts tests that were tried but not
    re-run here (conservative: treats them as having p = 1)."""
    items = sorted(((p, k) for k, p in pvals.items() if np.isfinite(p)))
    m = max(m or 0, len(items))
    out, run = {}, 0.0
    for i, (p, k) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[k] = run
    for k, p in pvals.items():
        out.setdefault(k, float("nan"))
    return out

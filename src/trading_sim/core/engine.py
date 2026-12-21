"""Turns target weights into net daily returns, and measures them.

One engine serves the backtest and the live paper portfolios. A target decided on the close of
day t is traded at the close of t+1, so no return is earned before the decision was known.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

COST_PER_SIDE = 0.003  # commission + FX for a Thai retail account
YEAR = 252


@dataclass(frozen=True)
class Result:
    returns: pd.Series   # net daily portfolio return
    weights: pd.DataFrame  # weights held after each close (the rest is cash)
    turnover: pd.Series  # traded value / equity per day (one side)


def cash_returns(irx: pd.Series, index: pd.DatetimeIndex) -> pd.Series:
    """Daily T-bill return from the ^IRX yield (annual %), using yesterday's quote."""
    y = irx.reindex(index.union(irx.index)).ffill().reindex(index).shift(1).bfill().clip(lower=0.0)
    return ((1.0 + y / 100.0) ** (1.0 / YEAR) - 1.0).fillna(0.0)


def simulate(targets: pd.DataFrame, closes: pd.DataFrame, cash: pd.Series,
             cost: float = COST_PER_SIDE) -> Result:
    """`targets`: rows = decision dates, columns = assets, values = weights (sum <= 1).
    Returns start the session after the first trade. A held asset with no price that day earns 0."""
    cols = list(targets.columns)
    px = closes[cols]
    idx = px.index
    if targets.empty:
        raise ValueError("no targets")
    if (targets.sum(axis=1) > 1 + 1e-9).any() or (targets < -1e-12).any().any():
        raise ValueError("targets must be long only and unlevered")
    r = px.pct_change(fill_method=None).fillna(0.0).to_numpy()
    c = cash.reindex(idx).fillna(0.0).to_numpy()
    trade_at: dict[int, np.ndarray] = {}
    for d, row in zip(targets.index, targets.fillna(0.0).to_numpy()):
        pos = int(idx.searchsorted(d, side="right"))  # the first session after the decision
        if pos < len(idx):
            trade_at[pos] = row
    if not trade_at:
        raise ValueError("no session after the first target")
    first = min(trade_at)
    w = np.zeros(len(cols))
    out, turn, held = [], [], []
    for i in range(first, len(idx)):
        gross = float(w @ r[i] + (1.0 - w.sum()) * c[i]) if i > first else 0.0
        w = w * (1.0 + r[i]) / (1.0 + gross) if i > first else w
        t = 0.0
        if i in trade_at:
            t = float(np.abs(trade_at[i] - w).sum())
            w = trade_at[i].copy()
        out.append((1.0 + gross) * (1.0 - t * cost) - 1.0)
        turn.append(t)
        held.append(w.copy())
    di = idx[first:]
    return Result(pd.Series(out, index=di), pd.DataFrame(held, index=di, columns=cols), pd.Series(turn, index=di))


def buy_and_hold(close: pd.Series, start: pd.Timestamp, cost: float = COST_PER_SIDE) -> pd.Series:
    """Net daily returns of buying at the close of `start` and never selling."""
    r = close.pct_change(fill_method=None).loc[start:].fillna(0.0).copy()
    r.iloc[0] = -cost
    return r


# ---- measures --------------------------------------------------------------------------------


def stats(returns: pd.Series, cash: pd.Series, turnover: pd.Series | None = None) -> dict:
    r = returns.dropna()
    ex = r - cash.reindex(r.index).fillna(0.0)
    eq = (1.0 + r).cumprod()
    peak = np.maximum(eq.cummax(), 1.0)
    sd = float(ex.std())
    return {
        "start": str(r.index[0].date()), "end": str(r.index[-1].date()),
        "cagr": float(eq.iloc[-1] ** (YEAR / len(r)) - 1.0),
        "vol": float(r.std() * np.sqrt(YEAR)),
        "sharpe": float(ex.mean() / sd * np.sqrt(YEAR)) if sd > 0 else float("nan"),
        "max_drawdown": float((eq / peak - 1.0).min()),
        "turnover": None if turnover is None else float(turnover.reindex(r.index).fillna(0).sum() / (len(r) / YEAR)),
    }


def cagr_at_vol(returns: pd.Series, bench: pd.Series, cash: pd.Series) -> float:
    """CAGR if the rule were scaled (with T-bill borrowing) to the benchmark's volatility."""
    r, b = returns.align(bench, join="inner")
    c = cash.reindex(r.index).fillna(0.0)
    k = float((b - c).std() / (r - c).std())
    return float((1.0 + c + k * (r - c)).prod() ** (YEAR / len(r)) - 1.0)


def sharpe_diff_test(returns: pd.Series, bench: pd.Series, cash: pd.Series, block: int = 21,
                     n_boot: int = 2000, seed: int = 0) -> dict:
    """Sharpe(rule) - Sharpe(benchmark), its 95% interval and one-sided p for H0: diff <= 0, from
    a paired circular block bootstrap (p from the distribution centred on the estimate)."""
    r, b = returns.align(bench, join="inner")
    c = cash.reindex(r.index).fillna(0.0)
    x, y = (r - c).to_numpy(), (b - c).to_numpy()
    n = len(x)
    sh = lambda m, s2: m / np.sqrt(s2)  # noqa: E731
    point = float((sh(x.mean(), x.var()) - sh(y.mean(), y.var())) * np.sqrt(YEAR))
    rng = np.random.default_rng(seed)
    nb = int(np.ceil(n / block))
    # sums over every circular block, so one draw is a sum of block sums (no big index arrays)
    tot = np.stack([x, x * x, y, y * y], axis=1)
    cs = np.vstack([np.zeros(4), np.cumsum(np.vstack([tot, tot[:block]]), axis=0)])
    blocks = cs[block:block + n] - cs[:n]
    s = blocks[rng.integers(0, n, (n_boot, nb))].sum(axis=1) / (nb * block)
    d = (sh(s[:, 0], s[:, 1] - s[:, 0] ** 2) - sh(s[:, 2], s[:, 3] - s[:, 2] ** 2)) * np.sqrt(YEAR)
    return {"diff": point, "lo": float(np.quantile(d, 0.025)), "hi": float(np.quantile(d, 0.975)),
            "p": float((1 + np.sum(d - point >= point)) / (n_boot + 1))}

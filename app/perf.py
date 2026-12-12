"""Paper equity curve and drawdown for a simple, fixed rule, compared with holding SPY over the same windows.

Rule (fixed, not tuned): every signal date, buy the source's "up" signals with the highest prob_up (at most `top_n`),
equal weight, at the next open, and sell at the close `horizon` sessions later (the scored window). Five-day trades
overlap, so capital is split into `horizon` sleeves: each date's picks get 1/horizon of the account. A date with no
"up" signal leaves its sleeve in cash. SPY gets the same sleeves over the same windows.

This uses only scored outcomes (realized_return / spy_return), so it can never peek past what the scorer saw.
It is an approximation: a date's whole 5-day result is booked on the signal date.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

ROUND_TRIP_COST = 0.001  # same as trading_sim.evaluation.scoring.ROUND_TRIP_COST (tests check)

CURVE_COLUMNS = ["as_of", "n_picks", "pick_return", "spy_return", "equity", "spy_equity", "drawdown", "spy_drawdown"]


def picks(outcomes: pd.DataFrame, source: str, top_n: int = 5) -> pd.DataFrame:
    """The rows the rule buys: per date, up to top_n 'up' signals of `source` with the highest prob_up."""
    g = outcomes[(outcomes["source"] == source) & (outcomes["direction"] == "up")]
    g = g.dropna(subset=["realized_return", "spy_return"])
    if g.empty:
        return g
    return (g.sort_values(["as_of", "prob_up", "ticker"], ascending=[True, False, True])
             .groupby("as_of", sort=True).head(top_n))


def _drawdown(equity: pd.Series) -> pd.Series:
    return equity / equity.cummax() - 1.0


def equity_curve(outcomes: pd.DataFrame, source: str, top_n: int = 5, horizon: int = 5) -> pd.DataFrame:
    """One row per scored date of `source` (dates with no pick stay in cash)."""
    if outcomes.empty or "realized_return" not in outcomes:
        return pd.DataFrame(columns=CURVE_COLUMNS)
    src = outcomes[outcomes["source"] == source].dropna(subset=["realized_return", "spy_return"])
    if src.empty:
        return pd.DataFrame(columns=CURVE_COLUMNS)
    dates = sorted(src["as_of"].unique())
    spy = src.groupby("as_of")["spy_return"].first().reindex(dates)
    p = picks(outcomes, source, top_n)
    by_day = p.groupby("as_of")["realized_return"].agg(["mean", "size"]).reindex(dates)
    pick_ret = (by_day["mean"] - ROUND_TRIP_COST).fillna(0.0)
    n = by_day["size"].fillna(0).astype(int)
    w = 1.0 / max(1, horizon)
    eq = (1.0 + w * pick_ret).cumprod()
    spy_eq = (1.0 + w * spy).cumprod()
    df = pd.DataFrame({
        "as_of": dates, "n_picks": n.to_numpy(), "pick_return": np.where(n.to_numpy() > 0, pick_ret.to_numpy(), np.nan),
        "spy_return": spy.to_numpy(), "equity": eq.to_numpy(), "spy_equity": spy_eq.to_numpy(),
    })
    df["drawdown"] = _drawdown(df["equity"])
    df["spy_drawdown"] = _drawdown(df["spy_equity"])
    return df[CURVE_COLUMNS]


def summary(curve: pd.DataFrame) -> dict:
    """Total return, max drawdown and win rate of the picks, each next to SPY."""
    if curve.empty:
        return {"days": 0}
    traded = curve.dropna(subset=["pick_return"])
    return {
        "days": len(curve),
        "trade_days": len(traded),
        "total": float(curve["equity"].iloc[-1] - 1.0),
        "spy_total": float(curve["spy_equity"].iloc[-1] - 1.0),
        "max_dd": float(curve["drawdown"].min()),
        "spy_max_dd": float(curve["spy_drawdown"].min()),
        "beat_spy_days": float((traded["pick_return"] > traded["spy_return"]).mean()) if len(traded) else float("nan"),
    }


def calibration_table(outcomes: pd.DataFrame, source: str, bins: int = 5) -> pd.DataFrame:
    """Per prob_up bin of one source: mean predicted, share that actually went up, count."""
    g = outcomes[outcomes["source"] == source].dropna(subset=["up"])
    if g.empty:
        return pd.DataFrame(columns=["predicted", "actual", "n"])
    edges = np.linspace(0, 1, bins + 1)
    b = pd.cut(g["prob_up"].astype(float), edges, include_lowest=True)
    out = g.assign(bin=b, upf=g["up"].astype(float)).groupby("bin", observed=True).agg(
        predicted=("prob_up", "mean"), actual=("upf", "mean"), n=("upf", "size"))
    return out.reset_index(drop=True)

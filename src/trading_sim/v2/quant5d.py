"""Quant 5D: a pooled L2 logistic regression on the v2 price features, 5-day horizon.

Target (fixed 2026-12-13): P(open(t+1) -> close(t+5) > 0), the ledger's primary window.
One model for all tickers (pooled panel), refit on every row whose 5-day label is already
known at the as_of close (a 5-session purge), so no label overlaps the forecast window.

All constants are pre-registered in docs/v2-design.md; do not tune them on backtest or
forward results.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from trading_sim.signals.schema import Signal, Source
from trading_sim.v2.features import MODEL_FEATURES

HORIZON_DAYS = 5
L2 = 1.0            # ridge penalty on standardized coefficients (intercept unpenalized)
MIN_TRAIN_ROWS = 2000
PROB_CLIP = (0.05, 0.95)
TRAIN_YEARS = 8     # rolling window of training dates


@dataclass
class LogitModel:
    features: list[str]
    mean: np.ndarray
    std: np.ndarray
    coef: np.ndarray          # [intercept, *features]
    n_train: int
    train_end: date | None = None
    base_rate: float = 0.5
    meta: dict = field(default_factory=dict)

    def _x(self, X: pd.DataFrame) -> np.ndarray:
        z = (X[self.features].to_numpy(dtype=float) - self.mean) / self.std
        z = np.nan_to_num(z, nan=0.0)  # a missing feature counts as its training mean
        return np.column_stack([np.ones(len(z)), z])

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        p = 1.0 / (1.0 + np.exp(-(self._x(X) @ self.coef)))
        return np.clip(p, *PROB_CLIP)

    def top_drivers(self, row: pd.Series, k: int = 3) -> list[tuple[str, float]]:
        z = (row[self.features].to_numpy(dtype=float) - self.mean) / self.std
        contrib = np.nan_to_num(z) * self.coef[1:]
        order = np.argsort(-np.abs(contrib))[:k]
        return [(self.features[i], round(float(contrib[i]), 3)) for i in order]


def fit_logit(X: pd.DataFrame, y: np.ndarray, features: list[str] = MODEL_FEATURES, l2: float = L2,
              iters: int = 50) -> LogitModel:
    """Newton / IRLS with an L2 penalty. Deterministic."""
    mask = ~np.isnan(y)
    X, y = X.loc[mask], y[mask].astype(float)
    raw = X[features].to_numpy(dtype=float)
    with warnings.catch_warnings():  # an all-NaN feature (e.g. no sector ETF) is fine: it gets 0
        warnings.simplefilter("ignore", RuntimeWarning)
        mean = np.nanmean(raw, axis=0)
        std = np.nanstd(raw, axis=0)
    mean = np.where(np.isfinite(mean), mean, 0.0)
    std = np.where((std > 1e-9) & np.isfinite(std), std, 1.0)
    z = np.nan_to_num((raw - mean) / std, nan=0.0)
    A = np.column_stack([np.ones(len(z)), z])
    w = np.zeros(A.shape[1])
    pen = np.full(A.shape[1], l2)
    pen[0] = 0.0
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-(A @ w)))
        g = A.T @ (p - y) + pen * w
        H = (A * (p * (1 - p))[:, None]).T @ A + np.diag(pen) + 1e-8 * np.eye(len(w))
        step = np.linalg.solve(H, g)
        w -= step
        if np.max(np.abs(step)) < 1e-8:
            break
    return LogitModel(features=list(features), mean=mean, std=std, coef=w, n_train=int(len(y)),
                      base_rate=float(y.mean()) if len(y) else 0.5)


def build_panel(features: dict[str, pd.DataFrame], labels: dict[str, pd.Series]) -> pd.DataFrame:
    """Stack per-ticker feature frames into one panel with columns ticker, date, y (label)."""
    parts = []
    for t, f in features.items():
        g = f.copy()
        g["y_ret"] = labels.get(t, pd.Series(np.nan, index=f.index)).reindex(f.index)
        g["ticker"] = t
        g["date"] = g.index
        parts.append(g.reset_index(drop=True))
    if not parts:
        return pd.DataFrame()
    return pd.concat(parts, ignore_index=True)


def train_rows(panel: pd.DataFrame, as_of: pd.Timestamp, calendar: pd.DatetimeIndex,
               horizon: int = HORIZON_DAYS, years: int = TRAIN_YEARS) -> pd.DataFrame:
    """Rows whose label window closed on or before `as_of` (purge: date <= the session
    `horizon` sessions before as_of), inside the rolling training window."""
    pos = calendar.searchsorted(as_of, side="right") - 1
    if pos - horizon < 0:
        return panel.iloc[0:0]
    last_ok = calendar[pos - horizon]
    first = as_of - pd.DateOffset(years=years)
    m = (panel["date"] <= last_ok) & (panel["date"] > first) & panel["y_ret"].notna()
    return panel.loc[m]


def fit_as_of(panel: pd.DataFrame, as_of: pd.Timestamp, calendar: pd.DatetimeIndex) -> LogitModel | None:
    rows = train_rows(panel, as_of, calendar)
    rows = rows.dropna(subset=["r1_z", "r5_z", "rsi14"])  # need at least the core entry features
    if len(rows) < MIN_TRAIN_ROWS:
        return None
    m = fit_logit(rows, (rows["y_ret"].to_numpy() > 0).astype(float))
    m.train_end = pd.Timestamp(rows["date"].max()).date()
    return m


def quant5d_signal(ticker: str, as_of: date, feat_row: pd.Series, model: LogitModel) -> Signal:
    p = float(model.predict(feat_row.to_frame().T)[0])
    return Signal(
        ticker=ticker,
        as_of=as_of,
        source=Source.QUANT_5D,
        prob_up=round(p, 4),
        confidence=round(min(1.0, abs(p - 0.5) * 4), 4),
        horizon_days=HORIZON_DAYS,
        meta={
            "model": "logit_l2_pooled",
            "n_train": model.n_train,
            "train_end": str(model.train_end),
            "base_rate": round(model.base_rate, 4),
            "drivers": model.top_drivers(feat_row),
        },
    )

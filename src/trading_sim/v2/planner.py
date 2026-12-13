"""Trade planner + risk guard: turns a quant_5d prob into a plan (buy or not, target range,
stop, how long to hold, how much). Long only.

All numbers fixed 2026-12-13 (docs/v2-design.md, section 5); do not tune.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

BUY_PROB = 0.55
EXIT_PROB = 0.45          # a later quant_5d prob below this is a "flip" exit
MAX_HOLD = 10             # sessions
EXCURSION_LOOKBACK = 500  # sessions of the ticker's own history for MFE / MAE quantiles
TARGET_Q, TARGET_HI_Q, STOP_Q = 0.50, 0.75, 0.75
TARGET_CLIP = (1.0, 4.0)  # in ATR
STOP_CLIP = (1.0, 3.0)
TRAIL_ATR = 1.5           # after +1.5 ATR the stop moves to break-even
RISK_PER_TRADE = 0.005    # 0.5% of equity lost at the stop
MAX_POSITION = 0.10       # 10% of equity per name
GAP_LOSS_CAP = 0.01       # a worst-case (1st percentile) overnight gap may cost at most 1% of equity
VIX_HALVE = 35.0
MAX_POSITIONS = 10
SECTOR_CAP = 0.30
EARNINGS_BLOCK_DAYS = 14  # calendar days; ~MAX_HOLD sessions. No new entry if earnings fall inside.


@dataclass
class Plan:
    action: str                           # buy | no_buy
    entry: float                          # reference: as_of close (fill is next open)
    atr: float
    target_lo: float
    target_hi: float
    stop: float
    target_atr: float
    stop_atr: float
    trail_atr: float | None
    max_hold_days: int
    size_pct: float | None
    exit_rules: list[str] = field(default_factory=list)
    risk_flags: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    def as_meta(self) -> dict:
        r = lambda x: None if x is None else round(float(x), 4)  # noqa: E731
        return {
            "action": self.action, "entry": r(self.entry), "atr": r(self.atr),
            "target_lo": r(self.target_lo), "target_hi": r(self.target_hi), "stop": r(self.stop),
            "target_atr": r(self.target_atr), "stop_atr": r(self.stop_atr), "trail_atr": self.trail_atr,
            "max_hold_days": self.max_hold_days, "size_pct": r(self.size_pct),
            "exit_rules": self.exit_rules, "risk_flags": self.risk_flags, "reasons": self.reasons,
        }


def regime_of(close: float, sma50: float | None, sma200: float | None) -> str:
    if sma200 is None or not np.isfinite(sma200):
        return "unknown"
    up = close > sma200 and (sma50 is None or not np.isfinite(sma50) or sma50 > sma200)
    return "bull" if up else "other"


def excursions(ohlc: pd.DataFrame, atr_s: pd.Series, horizon: int = MAX_HOLD,
               lookback: int = EXCURSION_LOOKBACK) -> pd.DataFrame:
    """For each past start date t (window fully inside the data): MFE / MAE over the next
    `horizon` sessions from open(t+1), in units of ATR(t). Only windows that end inside `ohlc`
    are returned, so passing history up to as_of never peeks past it."""
    o, h, lo = ohlc["open"], ohlc["high"], ohlc["low"]
    entry = o.shift(-1)
    fh = h[::-1].rolling(horizon, min_periods=horizon).max()[::-1].shift(-1)
    fl = lo[::-1].rolling(horizon, min_periods=horizon).min()[::-1].shift(-1)
    df = pd.DataFrame({"mfe": (fh - entry) / atr_s, "mae": (entry - fl) / atr_s}).dropna()
    return df.iloc[-lookback:]


def worst_gap(ohlc: pd.DataFrame, lookback: int = EXCURSION_LOOKBACK) -> float:
    """1st percentile of open/prev-close - 1 (a negative number), last `lookback` sessions."""
    g = (ohlc["open"] / ohlc["close"].shift(1) - 1.0).dropna().iloc[-lookback:]
    return float(np.quantile(g, 0.01)) if len(g) >= 50 else -0.05


def make_plan(
    *,
    prob_up: float,
    ohlc: pd.DataFrame,
    feat: pd.DataFrame,
    as_of: date,
    next_earnings: date | None = None,
    vix: float | None = None,
    news: dict | None = None,
    liquid: bool = True,
    ex: pd.DataFrame | None = None,
) -> Plan:
    """`ohlc` and `feat` (from features.compute_features) may run past as_of; both are cut at
    as_of here. `ex` is `excursions()` precomputed on the full history (backtest speed-up)."""
    ts = pd.Timestamp(as_of)
    ohlc, feat = ohlc[ohlc.index <= ts], feat[feat.index <= ts]
    row = feat.iloc[-1]
    close, a = float(row["close"]), float(row["atr14"])
    sma200 = float(row["sma200"]) if np.isfinite(row["sma200"]) else None
    sma50 = float(ohlc["close"].iloc[-50:].mean()) if len(ohlc) >= 50 else None
    reg = regime_of(close, sma50, sma200)
    if ex is None:
        ex = excursions(ohlc, feat["atr14"])
    else:  # precomputed on a longer history: keep only windows that ended by as_of
        pos = int(ohlc.index.searchsorted(ts, side="right")) - 1
        last_start = ohlc.index[pos - MAX_HOLD] if pos - MAX_HOLD >= 0 else ohlc.index[0] - pd.Timedelta(days=1)
        ex = ex[ex.index <= last_start].iloc[-EXCURSION_LOOKBACK:]
    hist_reg = feat.loc[ex.index]
    if reg != "unknown" and len(ex) >= 100:
        bull = (hist_reg["close"] > hist_reg["sma200"]).to_numpy()
        sub = ex[bull if reg == "bull" else ~bull]
        ex = sub if len(sub) >= 50 else ex
    if len(ex) >= 30:
        t_atr = float(np.clip(ex["mfe"].quantile(TARGET_Q), *TARGET_CLIP))
        t_hi_atr = float(np.clip(ex["mfe"].quantile(TARGET_HI_Q), t_atr, 6.0))
        s_atr = float(np.clip(ex["mae"].quantile(STOP_Q), *STOP_CLIP))
    else:
        t_atr, t_hi_atr, s_atr = 2.0, 3.0, 1.5
    flags, reasons = [], []
    action = "buy"
    if prob_up < BUY_PROB:
        action = "no_buy"
        reasons.append(f"prob_up {prob_up:.2f} < {BUY_PROB}")
    if sma200 is None or close <= sma200:
        action = "no_buy"
        reasons.append("below SMA200 (regime filter)")
    if not liquid:
        action = "no_buy"
        flags.append("low_liquidity")
    if next_earnings is not None:
        days = (next_earnings - as_of).days
        if 0 <= days <= EARNINGS_BLOCK_DAYS:
            flags.append(f"earnings_in_{days}d")
            action = "no_buy"
            reasons.append("earnings inside the holding window")
    if news:
        if news.get("veto"):
            flags.append("news_veto")
            action = "no_buy"
            reasons.append("negative tier-1 news not priced in")
        if news.get("exit"):
            flags.append("news_exit")
    size = None
    if action == "buy" and a > 0:
        stop_pct = s_atr * a / close
        size = min(MAX_POSITION, RISK_PER_TRADE / stop_pct, GAP_LOSS_CAP / max(1e-4, -worst_gap(ohlc)))
        if vix is not None and vix > VIX_HALVE:
            size /= 2
            flags.append("vix_high")
    return Plan(
        action=action, entry=close, atr=a,
        target_lo=close + t_atr * a, target_hi=close + t_hi_atr * a, stop=close - s_atr * a,
        target_atr=t_atr, stop_atr=s_atr, trail_atr=TRAIL_ATR, max_hold_days=MAX_HOLD, size_pct=size,
        exit_rules=[
            f"target {t_atr:.1f} ATR (P50 of past MFE)",
            f"stop {s_atr:.1f} ATR (P75 of past MAE)",
            f"stop to break-even after +{TRAIL_ATR:.1f} ATR",
            f"time: close of session {MAX_HOLD}",
            f"flip: quant_5d prob < {EXIT_PROB}",
            "news: negative severity-3 headline -> exit at open",
        ],
        risk_flags=flags, reasons=reasons,
    )


def pick_portfolio(cands: pd.DataFrame, held: dict[str, float], sector_of: dict[str, str],
                   max_positions: int = MAX_POSITIONS, sector_cap: float = SECTOR_CAP) -> list[str]:
    """Choose new entries from `cands` (columns ticker, prob_up, size_pct; buys only), highest
    prob first, respecting the position count and the sector cap. `held` maps ticker -> weight."""
    chosen = []
    weights = dict(held)
    for r in cands.sort_values("prob_up", ascending=False).itertuples():
        if r.ticker in weights:
            continue
        if len(weights) >= max_positions:
            break
        sec = sector_of.get(r.ticker, "?")
        sec_w = sum(w for t, w in weights.items() if sector_of.get(t, "?") == sec)
        if sec_w + r.size_pct > sector_cap + 1e-9:
            continue
        weights[r.ticker] = r.size_pct
        chosen.append(r.ticker)
    return chosen

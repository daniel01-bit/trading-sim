"""The eight pre-registered v3 rules (docs/v3-core-design.md). Do not tune: a change needs a new
name and a new row in docs/strategies-tried.md.

Each rule maps adjusted closes (and the daily T-bill return) to a table of target weights with
one row per decision date. A row uses only closes up to and including its own date.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MONTH, YEAR = 21, 252
VOL_TARGET, VOL_WINDOW, VOL_BAND = 0.15, 20, 0.10
TREND_MONTHS = (3, 6, 9, 12)
GTAA = ("SPY", "EFA", "IEF", "DBC", "VNQ")
SECTORS = ("XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY")
SECTOR_HOLD, SECTOR_KEEP = 3, 5
STOCK_HOLD, STOCK_KEEP, STOCK_PER_SECTOR = 10, 20, 3
ETFS = tuple(dict.fromkeys(("SPY", *GTAA, *SECTORS)))
ETF_RULES = ("core_vol", "core_trend", "core_gtaa", "core_dual", "sector_mom", "core_blend")
STOCK_RULES = ("stock_mom", "stock_multi")
RULES = ETF_RULES + STOCK_RULES
MAIN = "core_blend"
BLEND = ("core_vol", "sector_mom", "core_gtaa")


def month_ends(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Last session of each finished month. The latest month counts only when no weekday is left
    in it, so a live run mid-month does not treat today as a month end. (An exchange holiday on
    the last weekday only delays that decision by one session.)"""
    s = pd.Series(index, index=index)
    last = pd.DatetimeIndex(s.groupby([index.year, index.month]).last())
    if len(last) and (last[-1] + pd.offsets.BDay(1)).month == last[-1].month:
        last = last[:-1]
    return last


def _frame(rows: dict, cols: list[str]) -> pd.DataFrame:
    """{date: {asset: weight}} -> table in date order (from_dict may reorder the dates)."""
    return pd.DataFrame(list(rows.values()), index=pd.DatetimeIndex(list(rows)), columns=cols, dtype=float).fillna(0.0)


def _cash_window(cash: pd.Series, n: int) -> pd.Series:
    """T-bill return over the last n sessions."""
    return np.expm1(np.log1p(cash).rolling(n).sum())


def core_vol(closes: pd.DataFrame, cash: pd.Series, asset: str = "SPY") -> pd.DataFrame:
    c = closes[asset].dropna()
    vol = c.pct_change().rolling(VOL_WINDOW).std() * np.sqrt(YEAR)
    want = (VOL_TARGET / vol).clip(upper=1.0).dropna()
    rows, cur = {}, None
    for d, t in want.items():
        if cur is None or abs(t - cur) > VOL_BAND:
            cur = float(t)
            rows[d] = cur
    return pd.DataFrame({asset: rows}, dtype=float)


def core_trend(closes: pd.DataFrame, cash: pd.Series, asset: str = "SPY") -> pd.DataFrame:
    c = closes[asset].dropna()
    bills = cash.reindex(c.index).fillna(0.0)
    votes = [(c / c.shift(m * MONTH) - 1.0 > _cash_window(bills, m * MONTH)).astype(float) for m in TREND_MONTHS]
    share = (sum(votes) / len(votes))[c.shift(max(TREND_MONTHS) * MONTH).notna()]
    return share.reindex(month_ends(c.index)).dropna().to_frame(asset)


def core_gtaa(closes: pd.DataFrame, cash: pd.Series) -> pd.DataFrame:
    c = closes[list(GTAA)].dropna()
    m = c.reindex(month_ends(c.index))
    sma = m.rolling(10).mean()
    return ((m > sma).astype(float) / len(GTAA))[sma.notna().all(axis=1)]


def core_dual(closes: pd.DataFrame, cash: pd.Series) -> pd.DataFrame:
    cols = ["SPY", "EFA", "IEF"]
    c = closes[cols].dropna()
    r12 = c / c.shift(YEAR) - 1.0
    bills = _cash_window(cash.reindex(c.index).fillna(0.0), YEAR)
    rows = {}
    for d in month_ends(c.index):
        r = r12.loc[d]
        if r.isna().any():
            continue
        pick = "IEF" if r["SPY"] <= bills.loc[d] else ("SPY" if r["SPY"] >= r["EFA"] else "EFA")
        rows[d] = {k: float(k == pick) for k in cols}
    return _frame(rows, cols)


def hold_with_buffer(order: list[str], held: list[str], n: int, keep: int, group: dict[str, str] | None = None,
                     per_group: int | None = None) -> list[str]:
    """`order` is best first. Keep holdings still inside the top `keep`; fill up to n from the
    top, at most `per_group` names in one group."""
    top = set(order[:keep])
    out = [h for h in held if h in top]
    for t in order:
        if len(out) >= n:
            break
        if t in out:
            continue
        if group and per_group and sum(group.get(x, "?") == group.get(t, "?") for x in out) >= per_group:
            continue
        out.append(t)
    return out


def sector_mom(closes: pd.DataFrame, cash: pd.Series, assets: tuple[str, ...] = SECTORS) -> pd.DataFrame:
    cols = list(assets)
    c = closes[cols].dropna()
    mom = c.shift(MONTH) / c.shift(YEAR) - 1.0
    r12 = c / c.shift(YEAR) - 1.0
    bills = _cash_window(cash.reindex(c.index).fillna(0.0), YEAR)
    held: list[str] = []
    rows = {}
    for d in month_ends(c.index):
        m = mom.loc[d]
        if m.isna().any():
            continue
        held = hold_with_buffer(list(m.sort_values(ascending=False, kind="stable").index), held, SECTOR_HOLD, SECTOR_KEEP)
        rows[d] = {k: (1.0 / SECTOR_HOLD if k in held and r12.at[d, k] > bills.loc[d] else 0.0) for k in cols}
    return _frame(rows, cols)


def stock_scores(closes: pd.DataFrame, kind: str) -> pd.DataFrame:
    """Higher = better; one row per month end. NaN until a stock has a year of prices."""
    r12 = closes.shift(MONTH) / closes.shift(YEAR) - 1.0
    ends = month_ends(closes.index)
    if kind == "stock_mom":
        return r12.reindex(ends)
    vol = closes.pct_change(fill_method=None).rolling(60).std()
    high = closes / closes.rolling(YEAR).max()
    last = closes / closes.shift(MONTH) - 1.0
    ok = r12.notna() & closes.notna()
    parts = [r12, -vol, high, -last]
    return (sum(p.where(ok).rank(axis=1, pct=True) for p in parts) / len(parts)).reindex(ends)


def stock_rule(closes: pd.DataFrame, kind: str, sector_of: dict[str, str]) -> pd.DataFrame:
    held: list[str] = []
    rows = {}
    for d, s in stock_scores(closes, kind).iterrows():
        s = s[closes.loc[d].notna()].dropna()
        if len(s) < STOCK_KEEP:
            continue
        order = list(s.sort_values(ascending=False, kind="stable").index)
        held = hold_with_buffer(order, held, STOCK_HOLD, STOCK_KEEP, sector_of, STOCK_PER_SECTOR)
        rows[d] = {t: 1.0 / STOCK_HOLD for t in held}
    return _frame(rows, list(closes.columns))


def core_blend(closes: pd.DataFrame, cash: pd.Series) -> pd.DataFrame:
    """Thirds of BLEND. Decision dates: every month end (back to thirds) and every core_vol change."""
    parts = [globals()[n](closes, cash) for n in BLEND]
    start = max(p.index[0] for p in parts)
    dates = parts[0].index.union(month_ends(closes["SPY"].dropna().index))
    dates = dates[dates >= start]
    cols = list(dict.fromkeys(c for p in parts for c in p.columns))
    out = pd.DataFrame(0.0, index=dates, columns=cols)
    for p in parts:
        out = out.add(p.reindex(dates.union(p.index)).ffill().reindex(dates) / len(parts), fill_value=0.0)
    return out[cols]


def targets(name: str, closes: pd.DataFrame, cash: pd.Series, sector_of: dict[str, str] | None = None) -> pd.DataFrame:
    if name in STOCK_RULES:
        return stock_rule(closes, name, sector_of or {})
    if name not in ETF_RULES:
        raise KeyError(name)
    return globals()[name](closes, cash)

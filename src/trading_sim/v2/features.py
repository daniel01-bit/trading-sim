"""Price features for the v2 sources, computed for every date of a ticker's history at once.

Every rolling window is causal: the row for date t uses only bars dated <= t (the close of t
included, because signals are made after the close). Tests check this by truncating the
history and comparing rows.

Groups (docs/v2-design.md, section 2):
    A regime      where the stock sits in its 1-3 month trend
    B entry       the last 1-5 days (what Quant 5D is mostly about)
    C target/stop volatility scale for targets and stops
    D risk        market and sector backdrop
"""

from __future__ import annotations

import numpy as np
import pandas as pd

FEATURES_A = ["log_px_sma50", "log_px_sma200", "sma50_gt_200", "log_ema50_ema150", "adx14", "di_diff14",
              "rs63_spy", "rs126_spy"]
FEATURES_B = ["r1_z", "r5_z", "rsi2", "rsi14", "bb_z", "dist_sma20_atr", "vol_ratio", "gap_atr", "macd_hist_chg"]
FEATURES_C = ["atr_pct", "vol20", "log_px_52wh"]
FEATURES_D = ["beta120", "vix_z", "sector_trend", "spy_px_sma200", "spy_r5_z"]
MODEL_FEATURES = FEATURES_A + FEATURES_B + FEATURES_C + FEATURES_D
CLIP = 5.0  # every feature is clipped to [-CLIP, CLIP] after scaling


def norm_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Lower-case columns, tz-naive normalized date index, sorted, no duplicates."""
    out = df.rename(columns=str.lower).copy()
    idx = pd.to_datetime(out.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    out.index = idx.normalize()
    out = out[~out.index.duplicated(keep="last")].sort_index()
    keep = [c for c in ("open", "high", "low", "close", "volume") if c in out.columns]
    out = out[keep].astype(float)
    return out.dropna(subset=["close"])


def _rsi(close: pd.Series, n: int) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = up / dn.replace(0, np.nan)
    rsi = 100 - 100 / (1 + rs)
    return rsi.fillna(100.0).where(dn.notna())


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def _adx(df: pd.DataFrame, n: int = 14) -> tuple[pd.Series, pd.Series]:
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus_dm = up.where((up > dn) & (up > 0), 0.0)
    minus_dm = dn.where((dn > up) & (dn > 0), 0.0)
    a = atr(df, n)
    pdi = 100 * plus_dm.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / a
    mdi = 100 * minus_dm.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    adx = dx.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return adx, pdi - mdi


def _align(s: pd.Series | None, index: pd.DatetimeIndex) -> pd.Series:
    if s is None:
        return pd.Series(np.nan, index=index)
    s = s.copy()
    idx = pd.to_datetime(s.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s.reindex(index, method="ffill")  # ffill only carries past values forward


def compute_features(
    df: pd.DataFrame,
    spy: pd.DataFrame,
    vix: pd.Series | None = None,
    sector: pd.Series | None = None,
) -> pd.DataFrame:
    """One row per date of `df`. Includes the raw helpers `atr14`, `close`, `sma200` and
    `dollar_vol20` (median 20-day close*volume) for the planner and the liquidity filter."""
    df = norm_ohlcv(df)
    spy = norm_ohlcv(spy).reindex(df.index, method="ffill")
    c, v = df["close"], df.get("volume", pd.Series(np.nan, index=df.index))
    r = c.pct_change()
    vol20 = r.rolling(20, min_periods=15).std()
    a14 = atr(df, 14)
    sma20, sma50, sma200 = (c.rolling(n, min_periods=n).mean() for n in (20, 50, 200))
    std20 = c.rolling(20, min_periods=20).std()
    ema50, ema150 = c.ewm(span=50, adjust=False, min_periods=50).mean(), c.ewm(span=150, adjust=False, min_periods=150).mean()
    adx, di = _adx(df, 14)
    spy_c = spy["close"]
    spy_r = spy_c.pct_change()
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    hist = macd - macd.ewm(span=9, adjust=False).mean()
    cov = r.rolling(120, min_periods=60).cov(spy_r)
    beta = cov / spy_r.rolling(120, min_periods=60).var()
    vix_a = _align(vix, df.index)
    lv = np.log(vix_a)
    sec = _align(sector, df.index)
    spy_vol20 = spy_r.rolling(20, min_periods=15).std()

    f = pd.DataFrame(index=df.index)
    # A regime
    f["log_px_sma50"] = np.log(c / sma50) / (vol20 * np.sqrt(50))
    f["log_px_sma200"] = np.log(c / sma200) / (vol20 * np.sqrt(200))
    f["sma50_gt_200"] = np.sign(sma50 - sma200)
    f["log_ema50_ema150"] = np.log(ema50 / ema150) / (vol20 * np.sqrt(100))
    f["adx14"] = (adx - 25.0) / 10.0
    f["di_diff14"] = di / 20.0
    f["rs63_spy"] = (np.log(c / c.shift(63)) - np.log(spy_c / spy_c.shift(63))) / (vol20 * np.sqrt(63))
    f["rs126_spy"] = (np.log(c / c.shift(126)) - np.log(spy_c / spy_c.shift(126))) / (vol20 * np.sqrt(126))
    # B entry
    f["r1_z"] = r / vol20
    f["r5_z"] = c.pct_change(5) / (vol20 * np.sqrt(5))
    f["rsi2"] = (_rsi(c, 2) - 50.0) / 25.0
    f["rsi14"] = (_rsi(c, 14) - 50.0) / 10.0
    f["bb_z"] = (c - sma20) / std20
    f["dist_sma20_atr"] = (c - sma20) / a14
    f["vol_ratio"] = np.log(v / v.rolling(20, min_periods=15).median()).replace([np.inf, -np.inf], np.nan)
    f["gap_atr"] = (df["open"] - c.shift(1)) / a14.shift(1) if "open" in df else np.nan
    f["macd_hist_chg"] = hist.diff() / a14
    # C target / stop scale
    f["atr_pct"] = (a14 / c) * 100.0 - 2.0
    f["vol20"] = vol20 * 100.0 - 2.0
    f["log_px_52wh"] = np.log(c / c.rolling(252, min_periods=200).max()) / (vol20 * np.sqrt(20))
    # D risk / backdrop
    f["beta120"] = beta - 1.0
    f["vix_z"] = (lv - lv.rolling(252, min_periods=120).mean()) / lv.rolling(252, min_periods=120).std()
    f["sector_trend"] = np.log(sec / sec.rolling(50, min_periods=50).mean()) * 20.0
    f["spy_px_sma200"] = np.log(spy_c / spy_c.rolling(200, min_periods=200).mean()) * 10.0
    f["spy_r5_z"] = spy_c.pct_change(5) / (spy_vol20 * np.sqrt(5))

    f = f.replace([np.inf, -np.inf], np.nan).clip(-CLIP, CLIP)
    # raw helpers (not model inputs)
    f["close"] = c
    f["atr14"] = a14
    f["sma200"] = sma200
    f["dollar_vol20"] = (c * v).rolling(20, min_periods=15).median()
    return f


def tradable_forward_return(df: pd.DataFrame, horizon: int = 5) -> pd.Series:
    """Label for date t: open(t+1) -> close(t+horizon), the same window the ledger scores.
    NaN where the window is not complete yet. Never use this as a feature."""
    df = norm_ohlcv(df)
    entry = df["open"].shift(-1)
    exit_px = df["close"].shift(-horizon)
    return exit_px / entry - 1.0

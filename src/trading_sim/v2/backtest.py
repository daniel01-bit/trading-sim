"""Walk-forward backtest of the v2 price sources (pre-registered in docs/v2-design.md s.7).

- Data: daily adjusted OHLCV from 2014 for LARGE_30 + MID_40, SPY, ^VIX, sector ETFs.
- quant_5d refit at the first session of every month on the previous TRAIN_YEARS, with a
  5-session purge; predicts every session of that month. Tests start 2017-01.
- Compared with always_up, random, follow_spy, reversal (and earnings_drift where yfinance has
  earnings dates). news_event, council and combined_v2 need live news and cannot be backtested.
- Direction metrics use the ledger's rules (next open -> close t+5, FLAT band, 0.1% cost).
- Trades use the planner + triple barrier (0.2% round trip), and are compared with a control
  that picks random names from the same eligible set with the same exits.
- Intervals: 95% circular block bootstrap over dates, blocks of 10 sessions.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from trading_sim.v2 import universe as U
from trading_sim.v2.baselines import follow_spy_series
from trading_sim.v2.features import compute_features, norm_ohlcv, tradable_forward_return
from trading_sim.v2.planner import (BUY_PROB, EARNINGS_BLOCK_DAYS, EXIT_PROB, MAX_POSITIONS, excursions, make_plan,
                                    pick_portfolio)
from trading_sim.v2.quant5d import build_panel, fit_as_of
from trading_sim.v2.trades import (block_bootstrap_mean, bootstrap_p_positive, cagr, holm, max_drawdown, quintile_spread_by_date,
                                   rank_ic_by_date, simulate_trade, trade_summary)

log = logging.getLogger(__name__)
TEST_START = pd.Timestamp("2017-01-01")
SPLIT = pd.Timestamp("2022-01-01")   # report 2017-2021 and 2022-on separately
BLOCK = 10
N_BOOT = 2000
FLAT_BAND = 0.05
COST = 0.001


@dataclass
class Data:
    hist: dict[str, pd.DataFrame]
    spy: pd.DataFrame
    vix: pd.Series | None
    sectors: dict[str, pd.Series]
    earnings: dict[str, list]  # ticker -> list[EarningsEvent]


def _reversal_probs(close: pd.Series, spy_close: pd.Series) -> pd.Series:
    rel = (close.pct_change() - spy_close.reindex(close.index).pct_change())
    sd = rel.shift(1).rolling(60, min_periods=30).std()
    return (0.5 - 0.125 * (rel / sd).clip(-2, 2)).round(4)


def _random_prob(ticker: str, d: pd.Timestamp) -> float:
    digest = hashlib.sha256(f"{ticker.upper()}|{d.date().isoformat()}".encode()).digest()
    return round(0.25 + 0.5 * int.from_bytes(digest[:8], "big") / 2**64, 4)


def predictions(data: Data) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Long frame: ticker, as_of, source, prob_up, realized_return, spy_return, cap, liquid."""
    spy = data.spy
    cal = spy.index
    feats = {t: compute_features(h, spy, data.vix, data.sectors.get(U.SECTOR_ETF.get(t, "")))
             for t, h in data.hist.items() if len(h) > 300}
    labels = {t: tradable_forward_return(data.hist[t]) for t in feats}
    spy_lab = tradable_forward_return(spy)
    panel = build_panel(feats, labels)
    test_days = cal[(cal >= TEST_START) & spy_lab.reindex(cal).notna().to_numpy()]
    months = pd.Series(test_days, index=test_days).groupby([test_days.year, test_days.month]).first()
    q = []
    for first in months:
        model = fit_as_of(panel, first, cal)
        if model is None:
            continue
        end = first + pd.offsets.MonthBegin(1)
        rows = panel[(panel["date"] >= first) & (panel["date"] < end)]
        if rows.empty:
            continue
        p = model.predict(rows)
        q.append(pd.DataFrame({"ticker": rows["ticker"].to_numpy(), "as_of": rows["date"].to_numpy(),
                               "prob_up": np.round(p, 4)}))
        log.info("fit %s: n_train=%d", first.date(), model.n_train)
    qdf = pd.concat(q, ignore_index=True) if q else pd.DataFrame(columns=["ticker", "as_of", "prob_up"])
    qdf["source"] = "quant_5d"

    fs = follow_spy_series(spy["close"])
    base = []
    for t, f in feats.items():
        idx = f.index[(f.index >= TEST_START) & f.index.isin(test_days)]
        rev = _reversal_probs(data.hist[t]["close"], spy["close"]).reindex(idx)
        base.append(pd.DataFrame({"ticker": t, "as_of": idx, "source": "always_up", "prob_up": 0.55}))
        base.append(pd.DataFrame({"ticker": t, "as_of": idx, "source": "random",
                                  "prob_up": [_random_prob(t, d) for d in idx]}))
        base.append(pd.DataFrame({"ticker": t, "as_of": idx, "source": "follow_spy", "prob_up": fs.reindex(idx).to_numpy()}))
        base.append(pd.DataFrame({"ticker": t, "as_of": idx, "source": "reversal", "prob_up": rev.to_numpy()}))
    ed = earnings_drift_predictions(data, feats)
    allp = pd.concat([qdf, *base, ed], ignore_index=True).dropna(subset=["prob_up"])
    allp["as_of"] = pd.to_datetime(allp["as_of"])
    lab = pd.concat([pd.DataFrame({"ticker": t, "as_of": l.index, "realized_return": l.to_numpy()})
                     for t, l in labels.items()], ignore_index=True)
    liq = pd.concat([pd.DataFrame({"ticker": t, "as_of": f.index,
                                   "liquid": (f["dollar_vol20"] >= U.MIN_DOLLAR_VOLUME).to_numpy()})
                     for t, f in feats.items()], ignore_index=True)
    allp = allp.merge(lab, on=["ticker", "as_of"], how="left").merge(liq, on=["ticker", "as_of"], how="left")
    allp["spy_return"] = spy_lab.reindex(allp["as_of"]).to_numpy()
    allp["cap"] = allp["ticker"].map(U.cap_bucket)
    allp = allp[allp["liquid"].fillna(False).astype(bool)].dropna(subset=["realized_return", "spy_return"])
    return allp, feats


def earnings_drift_predictions(data: Data, feats: dict[str, pd.DataFrame]) -> pd.DataFrame:
    from trading_sim.v2.earnings import earnings_drift_signal

    rows = []
    cal = data.spy.index
    for t, evs in data.earnings.items():
        if t not in data.hist:
            continue
        for ev in evs:
            try:
                s = earnings_drift_signal(ev, data.hist[t]["close"], data.spy["close"], cal)
            except Exception:
                continue
            rows.append({"ticker": t, "as_of": pd.Timestamp(s.as_of), "source": "earnings_drift", "prob_up": s.prob_up})
    df = pd.DataFrame(rows, columns=["ticker", "as_of", "source", "prob_up"])
    return df[df["as_of"] >= TEST_START] if not df.empty else df


# ---- direction metrics -------------------------------------------------------------------


def add_scores(p: pd.DataFrame) -> pd.DataFrame:
    """The ledger's score() fields, vectorized (same FLAT band and 0.1% cost)."""
    p = p.copy()
    up = (p["realized_return"] > 0).astype(float)
    beat = (p["realized_return"] > p["spy_return"]).astype(float)
    d = np.where(p["prob_up"] >= 0.5 + FLAT_BAND - 1e-12, 1, np.where(p["prob_up"] <= 0.5 - FLAT_BAND + 1e-12, -1, 0))
    p["dir"] = d
    p["brier"] = (p["prob_up"] - up) ** 2
    p["brier_vs_spy"] = (p["prob_up"] - beat) ** 2
    p["hit"] = np.where(d == 0, np.nan, np.where(d == 1, up, 1 - up))
    p["hit_vs_spy"] = np.where(d == 0, np.nan, np.where(d == 1, beat, 1 - beat))
    strat = np.where(d == 1, p["realized_return"] - COST, np.where(d == -1, -p["realized_return"] - COST, 0.0))
    # benchmark takes the same side in SPY (short-side bug fix 2026-12-13, as in scoring.py)
    p["excess"] = np.where(d == 0, np.nan, strat - d * p["spy_return"])
    return p


def _ratio_boot(num: np.ndarray, den: np.ndarray, block: int = BLOCK, n_boot: int = N_BOOT, seed: int = 0):
    """Point and 95% interval of sum(num)/sum(den) with dates resampled in circular blocks."""
    k = len(num)
    point = num.sum() / den.sum() if den.sum() > 0 else np.nan
    if k < 2 or den.sum() <= 0:
        return point, np.nan, np.nan
    rng = np.random.default_rng(seed)
    b = max(1, min(block, k))
    nb = int(np.ceil(k / b))
    starts = rng.integers(0, k, (n_boot, nb))
    idx = (starts[:, :, None] + np.arange(b)[None, None, :]).reshape(n_boot, -1)[:, :k] % k
    with np.errstate(invalid="ignore", divide="ignore"):
        vals = num[idx].sum(axis=1) / den[idx].sum(axis=1)
    vals = vals[np.isfinite(vals)]
    return point, float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975))


def direction_table(scored: pd.DataFrame) -> pd.DataFrame:
    """Per source: Brier, Brier skill vs always_up on the same rows, hit rates, mean excess; with
    95% block-bootstrap intervals."""
    out = []
    ref = scored[scored["source"] == "always_up"].set_index(["ticker", "as_of"])["brier"]
    for src, g in scored.groupby("source"):
        by = g.groupby("as_of")
        dates = by.size().index
        n = by.size().to_numpy(float)
        row = {"source": src, "n": int(len(g)), "n_dates": int(len(dates))}
        for name, col, active in [("brier", "brier", False), ("brier_vs_spy", "brier_vs_spy", False),
                                  ("hit_rate", "hit", True), ("hit_vs_spy", "hit_vs_spy", True), ("mean_excess", "excess", True)]:
            num = by[col].sum(min_count=1).fillna(0).to_numpy(float) if not active else by[col].sum().to_numpy(float)
            den = by[col].count().to_numpy(float) if active else n
            row[name], row[f"{name}_lo"], row[f"{name}_hi"] = _ratio_boot(num, den)
        r = ref.reindex(pd.MultiIndex.from_frame(g[["ticker", "as_of"]])).to_numpy(dtype=float)
        ok = ~np.isnan(r)
        if ok.any():
            gg = g.loc[ok].assign(ref=r[ok]).groupby("as_of")
            a, b = gg["brier"].sum().to_numpy(float), gg["ref"].sum().to_numpy(float)
            pt, lo, hi = _ratio_boot(a, b)
            row["bss_vs_always_up"], row["bss_vs_always_up_lo"], row["bss_vs_always_up_hi"] = 1 - pt, 1 - hi, 1 - lo
        row["share_active"] = float((g["dir"] != 0).mean())
        out.append(row)
    return pd.DataFrame(out)


def cross_section_table(scored: pd.DataFrame, sources=("quant_5d", "reversal", "random")) -> pd.DataFrame:
    rows = []
    for src in sources:
        g = scored[scored["source"] == src].rename(columns={})
        if g.empty:
            continue
        ic = rank_ic_by_date(g)
        qs = quintile_spread_by_date(g)
        m, lo, hi = block_bootstrap_mean(ic, block=BLOCK, n_boot=N_BOOT)
        row = {"source": src, "ic_dates": int(len(ic)), "rank_ic": m, "rank_ic_lo": lo, "rank_ic_hi": hi}
        if not qs.empty:
            for name, s in [("top_minus_bottom", qs["top"] - qs["bottom"]), ("top_minus_all", qs["top"] - qs["all"])]:
                row[name], row[f"{name}_lo"], row[f"{name}_hi"] = block_bootstrap_mean(s, block=BLOCK, n_boot=N_BOOT)
        rows.append(row)
    return pd.DataFrame(rows)


# ---- trades ------------------------------------------------------------------------------


def _next_earn_lookup(data: Data) -> dict[str, np.ndarray]:
    out = {}
    for t, evs in data.earnings.items():
        out[t] = np.array(sorted({pd.Timestamp(e.when.date()) for e in evs}), dtype="datetime64[ns]")
    return out


def simulate_portfolio(data: Data, scored: pd.DataFrame, feats: dict[str, pd.DataFrame], control_seed: int | None = None,
                       max_hold: int | None = None):
    """Daily: buy plans from quant_5d (or, with control_seed, random names from the same eligible
    set, same count, same exits), max 10 positions, sector cap. Returns (trades, daily returns).
    `max_hold` overrides the plan's time stop (quant_5d_hold60 uses 60)."""
    q = scored[scored["source"] == "quant_5d"].copy()
    earn = _next_earn_lookup(data)
    flips = {t: set(g.loc[g["prob_up"] < EXIT_PROB, "as_of"]) for t, g in q.groupby("ticker")}
    exs = {t: excursions(norm_ohlcv(data.hist[t]), feats[t]["atr14"]) for t in feats}
    ohlc = {t: norm_ohlcv(data.hist[t]) for t in feats}
    rng = np.random.default_rng(control_seed) if control_seed is not None else None
    held: dict[str, tuple[float, pd.Timestamp]] = {}  # ticker -> (weight, exit_date)
    trades = []
    for d, g in q.groupby("as_of"):
        held = {t: v for t, v in held.items() if v[1] > d}
        f_ok = []
        for r in g.itertuples():
            f = feats[r.ticker]
            if d not in f.index:
                continue
            row = f.loc[d]
            if not (np.isfinite(row["sma200"]) and row["close"] > row["sma200"]):
                continue
            e = earn.get(r.ticker)
            if e is not None and len(e):
                i = np.searchsorted(e, np.datetime64(d), side="right")
                if i < len(e) and (pd.Timestamp(e[i]) - d).days <= EARNINGS_BLOCK_DAYS:
                    continue
            f_ok.append(r)
        if not f_ok:
            continue
        elig = pd.DataFrame([{"ticker": r.ticker, "prob_up": r.prob_up} for r in f_ok])
        if rng is None:
            cands = elig[elig["prob_up"] >= BUY_PROB]
        else:
            k = int((elig["prob_up"] >= BUY_PROB).sum())
            cands = elig.sample(n=min(k, len(elig)), random_state=int(rng.integers(0, 2**31))) if k else elig.iloc[0:0]
            cands = cands.assign(prob_up=rng.random(len(cands)))  # random order for the pick
        if cands.empty or len(held) >= MAX_POSITIONS:
            continue
        plans = {}
        for t in cands["ticker"]:
            pl = make_plan(prob_up=max(BUY_PROB, float(elig.loc[elig["ticker"] == t, "prob_up"].iloc[0])),
                           ohlc=ohlc[t], feat=feats[t], as_of=d.date(), ex=exs[t])
            if pl.action == "buy" and pl.size_pct:
                plans[t] = pl
        if not plans:
            continue
        c2 = cands[cands["ticker"].isin(plans)].assign(size_pct=[plans[t].size_pct for t in cands["ticker"] if t in plans])
        for t in pick_portfolio(c2, {k: v[0] for k, v in held.items()}, U.SECTOR_ETF):
            pl = plans[t]
            res = simulate_trade(ohlc[t], d, atr=pl.atr, target_atr=pl.target_atr, stop_atr=pl.stop_atr,
                                 max_hold=max_hold or pl.max_hold_days, trail_after_atr=pl.trail_atr,
                                 flip_dates=None if rng is not None else flips.get(t))
            if res is None:
                continue
            held[t] = (pl.size_pct, res.exit_date)
            trades.append({"ticker": t, "as_of": d, "cap": U.cap_bucket(t), "weight": pl.size_pct, **res.as_dict()})
    tr = pd.DataFrame(trades)
    return tr, daily_returns(tr, ohlc, data.spy.index)


def daily_returns(tr: pd.DataFrame, ohlc: dict[str, pd.DataFrame], cal: pd.DatetimeIndex) -> pd.Series:
    """Mark-to-market portfolio return per session from the trade list (weights fixed at entry;
    cash earns 0; cost booked on the exit day)."""
    r = pd.Series(0.0, index=cal[cal >= TEST_START])
    for x in tr.itertuples():
        h = ohlc[x.ticker]
        e, xd = pd.Timestamp(x.entry_date), pd.Timestamp(x.exit_date)
        seg = h.loc[e:xd]
        closes = seg["close"].to_numpy(float)
        rets = np.empty(len(seg))
        prev = x.entry_px
        for i in range(len(seg)):
            px = x.exit_px if i == len(seg) - 1 else closes[i]
            rets[i] = px / prev - 1.0
            prev = px
        rets[-1] -= 0.002
        r.loc[seg.index] = r.loc[seg.index].to_numpy() + x.weight * rets
    return r


def portfolio_stats(daily: pd.Series, spy: pd.DataFrame, tr: pd.DataFrame) -> dict:
    spy_r = spy["close"].pct_change().reindex(daily.index).fillna(0)
    exposure = 0.0
    if not tr.empty:
        days = pd.Series(0.0, index=daily.index)
        for x in tr.itertuples():
            days.loc[pd.Timestamp(x.entry_date):pd.Timestamp(x.exit_date)] += x.weight
        exposure = float(days.mean())
    sharpe = float(daily.mean() / daily.std() * np.sqrt(252)) if daily.std() > 0 else float("nan")
    return {
        "cagr": cagr(daily), "max_drawdown": max_drawdown(daily), "sharpe": sharpe, "avg_exposure": exposure,
        "spy_cagr": cagr(spy_r), "spy_max_drawdown": max_drawdown(spy_r),
        "spy_same_exposure_cagr": cagr(spy_r * exposure), "spy_same_exposure_max_dd": max_drawdown(spy_r * exposure),
    }


def period_mask(df: pd.DataFrame, col: str = "as_of") -> dict[str, pd.Series]:
    d = pd.to_datetime(df[col])
    return {"all": d >= TEST_START, "2017-2021": (d >= TEST_START) & (d < SPLIT), "2022-on": d >= SPLIT}


# ---- added 2026-12-13 after review (docs/v2-design.md s.9): significance, net long-only,
# ---- and the SPY overlays. None of this changes a v2 rule or a past result.

# Sources tried so far, per docs/strategies-tried.md (baselines not counted): council, quant
# (a 3-way pick, counts 3), combined, reversal, news_split, quant_5d, earnings_drift,
# news_event, combined_v2, legacy buy_hold, legacy council v1, spy_vol_target, spy_sma200,
# quant_5d_hold60.
N_SOURCES_TRIED = 16
TESTS_PER_SOURCE = 2              # rank IC > 0 and Brier skill vs always_up > 0
THAI_COST_PER_SIDE = 0.003        # commission + FX for a Thai retail account
HOLD60 = 60


def significance_table(scored: pd.DataFrame, sources=("quant_5d", "reversal", "earnings_drift", "follow_spy")) -> pd.DataFrame:
    """One-sided bootstrap p-values (blocks of BLOCK dates) for rank IC > 0 and for Brier skill
    vs always_up > 0, then Holm-adjusted over N_SOURCES_TRIED * TESTS_PER_SOURCE tests."""
    ref = scored[scored["source"] == "always_up"].set_index(["ticker", "as_of"])["brier"]
    pv, rows = {}, []
    for src in sources:
        g = scored[scored["source"] == src]
        if g.empty:
            continue
        ic = rank_ic_by_date(g) if src not in ("follow_spy", "earnings_drift") else pd.Series(dtype=float)
        r = ref.reindex(pd.MultiIndex.from_frame(g[["ticker", "as_of"]])).to_numpy(dtype=float)
        diff = (pd.Series(r - g["brier"].to_numpy(), index=g["as_of"].to_numpy()).dropna()
                .groupby(level=0).mean().sort_index())
        if len(ic) > 1:
            pv[f"{src}|rank_ic"] = bootstrap_p_positive(ic, block=BLOCK, n_boot=N_BOOT)
            rows.append({"source": src, "test": "rank IC > 0", "estimate": float(ic.mean()), "p": pv[f"{src}|rank_ic"]})
        if len(diff) > 1:
            pv[f"{src}|bss"] = bootstrap_p_positive(diff, block=BLOCK, n_boot=N_BOOT)
            rows.append({"source": src, "test": "Brier better than always_up", "estimate": float(diff.mean()),
                         "p": pv[f"{src}|bss"]})
    adj = holm(pv, m=N_SOURCES_TRIED * TESTS_PER_SOURCE)
    for row in rows:
        key = f"{row['source']}|{'rank_ic' if row['test'].startswith('rank') else 'bss'}"
        row["p_holm"] = adj[key]
        row["passes_0.05_holm"] = bool(adj[key] < 0.05)
    return pd.DataFrame(rows)


def long_only_net(scored: pd.DataFrame, source: str, cost_per_side: float = THAI_COST_PER_SIDE) -> dict:
    """Long the top fifth by prob each date for 5 days (equal weight), net of a round trip at
    `cost_per_side`, against (a) the equal-weight universe held passively and (b) SPY.
    Overlapping daily cohorts, so the interval uses date blocks."""
    g = scored[scored["source"] == source]
    qs = quintile_spread_by_date(g)
    if qs.empty:
        return {}
    spy = g.groupby("as_of")["spy_return"].first().reindex(qs.index)
    rt = 2 * cost_per_side
    out = {"source": source, "dates": int(len(qs)), "round_trip_cost": rt}
    for name, s in [("top_minus_universe_net", qs["top"] - qs["all"] - rt), ("top_minus_spy_net", qs["top"] - spy - rt),
                    ("top_minus_universe_gross", qs["top"] - qs["all"])]:
        m, lo, hi = block_bootstrap_mean(s, block=BLOCK, n_boot=N_BOOT)
        out[name], out[f"{name}_lo"], out[f"{name}_hi"] = m, lo, hi
    return out


def spy_overlay(spy: pd.DataFrame, kind: str, cost_per_side: float = THAI_COST_PER_SIDE) -> pd.DataFrame:
    """Daily returns of an SPY exposure rule, net of cost on every change in exposure.

    Timing (strict): exposure for the return close(t) -> close(t+1) is decided from closes up
    to t-1 and traded at the close of t, so the signal is known a full session before use.
    - spy_sma200: exposure 1 if close(t-1) > SMA200(t-1), else 0 (cash at 0%).
    - spy_vol_target: exposure = min(1, 15% / (20-day realized vol at t-1, annualized)),
      changed only when it moves more than 0.10 from the current exposure.
    Returns columns ret, exposure."""
    c = spy["close"].astype(float)
    r_next = c.pct_change().shift(-1)  # return from close t to close t+1, indexed t
    if kind == "spy_sma200":
        sma = c.rolling(200, min_periods=200).mean()
        target = (c > sma).astype(float).where(sma.notna())
    elif kind == "spy_vol_target":
        vol = c.pct_change().rolling(20, min_periods=20).std() * np.sqrt(252)
        target = (VOL_TARGET / vol).clip(upper=1.0)
    else:
        raise ValueError(kind)
    target = target.shift(1)  # known at the close of t-1
    exp = np.full(len(c), np.nan)
    cur = np.nan
    for i, t in enumerate(target.to_numpy()):
        if np.isnan(t):
            continue
        if np.isnan(cur) or kind == "spy_sma200" or abs(t - cur) > VOL_BAND:
            cur = t
        exp[i] = cur
    e = pd.Series(exp, index=c.index)
    turnover = e.diff().abs().fillna(e.abs())
    ret = (e * r_next - turnover * cost_per_side).shift(1)  # book the return on the day it lands
    return pd.DataFrame({"ret": ret, "exposure": e.shift(1)}).dropna()


VOL_TARGET = 0.15
VOL_BAND = 0.10


def overlay_stats(daily: pd.Series, spy_close: pd.Series, start: pd.Timestamp, end: pd.Timestamp | None = None) -> dict:
    d = daily[(daily.index >= start) & ((daily.index < end) if end is not None else True)]
    b = spy_close.pct_change().reindex(d.index).fillna(0)
    b.iloc[0] -= THAI_COST_PER_SIDE  # buy-and-hold pays one entry
    def st(x):
        sd = x.std()
        return {"cagr": cagr(x), "max_drawdown": max_drawdown(x), "vol": float(sd * np.sqrt(252)),
                "sharpe": float(x.mean() / sd * np.sqrt(252)) if sd > 0 else float("nan")}
    return {"rule": st(d), "spy_buy_hold": st(b), "start": str(d.index[0].date()), "end": str(d.index[-1].date())}


# ---- added 2026-12-13, second review (docs/v2-design.md s.10): a 20-seed random control and a
# ---- dataset fingerprint/snapshot. Reporting only; no rule of any source changes.

CONTROL_SEEDS = tuple(range(1, 21))
CONTROL_METRICS = ("cagr", "sharpe", "max_drawdown", "expectancy_r", "mean_ret", "n_trades")
PRICE_DECIMALS = 6


def control_distribution(data: Data, scored: pd.DataFrame, feats: dict[str, pd.DataFrame],
                         seeds=CONTROL_SEEDS, max_hold: int | None = None) -> pd.DataFrame:
    """One row per seed: the random-name control (same eligible set, same count, same exits)
    run once per seed. Columns: seed + CONTROL_METRICS."""
    rows = []
    for s in seeds:
        tr, daily = simulate_portfolio(data, scored, feats, control_seed=int(s), max_hold=max_hold)
        ps = portfolio_stats(daily, data.spy, tr)
        ts = trade_summary(tr)
        rows.append({"seed": int(s), "cagr": ps["cagr"], "sharpe": ps["sharpe"], "max_drawdown": ps["max_drawdown"],
                     "expectancy_r": ts.get("expectancy_r", float("nan")), "mean_ret": ts.get("mean_ret", float("nan")),
                     "n_trades": ts.get("n", 0)})
    return pd.DataFrame(rows)


def compare_to_controls(quant: dict, controls: pd.DataFrame) -> pd.DataFrame:
    """Per metric: quant's value, the controls' median / 10th / 90th percentile / min / max, and
    how many seeds did at least as well as quant (for max_drawdown, 'well' = shallower)."""
    rows = []
    for m in CONTROL_METRICS:
        if m not in controls:
            continue
        c = controls[m].astype(float).dropna()
        q = float(quant.get(m, float("nan")))
        better = int((c >= q).sum()) if np.isfinite(q) else 0  # max_drawdown is negative: higher = shallower
        rows.append({"metric": m, "quant": q, "median": float(c.median()) if len(c) else float("nan"),
                     "p10": float(c.quantile(0.10)) if len(c) else float("nan"),
                     "p90": float(c.quantile(0.90)) if len(c) else float("nan"),
                     "min": float(c.min()) if len(c) else float("nan"), "max": float(c.max()) if len(c) else float("nan"),
                     "seeds": int(len(c)), "seeds_at_least_quant": better})
    return pd.DataFrame(rows)


def canonical_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """Fixed columns, sorted dates, prices rounded to PRICE_DECIMALS, integer volume. The live run
    and a snapshot rerun both go through this, so they see exactly the same numbers."""
    if isinstance(df, pd.Series):
        out = df.to_frame("close")
    else:
        out = df[[c for c in ("open", "high", "low", "close", "volume") if c in df.columns]].copy()
    out.index = pd.to_datetime(out.index).normalize()
    out = out[~out.index.duplicated(keep="last")].sort_index()
    for c in out.columns:
        out[c] = out[c].fillna(0).round(0).astype("int64") if c == "volume" else out[c].astype(float).round(PRICE_DECIMALS)
    out.index.name = "date"
    return out


def _sha(df: pd.DataFrame) -> str:
    return hashlib.sha256(df.to_csv(lineterminator="\n", float_format=f"%.{PRICE_DECIMALS}f").encode()).hexdigest()


def _earn_frame(data: Data) -> pd.DataFrame:
    rows = [{"ticker": t, "announced": e.when.isoformat(), "eps_estimate": e.eps_estimate, "eps_actual": e.eps_actual,
             "surprise_pct": e.surprise_pct} for t in sorted(data.earnings) for e in data.earnings[t]]
    df = pd.DataFrame(rows, columns=["ticker", "announced", "eps_estimate", "eps_actual", "surprise_pct"])
    return df.sort_values(["ticker", "announced"]).reset_index(drop=True)


def data_series(data: Data, extra: dict[str, pd.DataFrame] | None = None) -> dict[str, pd.DataFrame]:
    """Every price series the backtest reads, by name: tickers, SPY, VIX, sector ETFs, extras."""
    s = {t: canonical_ohlcv(df) for t, df in data.hist.items()}
    s["SPY"] = canonical_ohlcv(data.spy)
    s[U.VIX] = canonical_ohlcv(data.vix)
    s.update({e: canonical_ohlcv(v) for e, v in data.sectors.items()})
    s.update({k: canonical_ohlcv(v) for k, v in (extra or {}).items()})
    return s


def dataset_fingerprint(data: Data, extra: dict[str, pd.DataFrame] | None = None) -> dict:
    """sha256 per series (canonical CSV) and for the earnings table, plus one overall hash over
    the sorted 'name sha' lines. Same data -> same hash -> same backtest result."""
    per = {k: _sha(v) for k, v in sorted(data_series(data, extra).items())}
    per["_earnings"] = hashlib.sha256(_earn_frame(data).to_csv(index=False, lineterminator="\n").encode()).hexdigest()
    overall = hashlib.sha256("".join(f"{k} {v}\n" for k, v in sorted(per.items())).encode()).hexdigest()
    last = max((v.index.max() for v in data_series(data, extra).values() if len(v)), default=None)
    return {"sha256": overall, "series": per, "last_date": None if last is None else f"{last:%Y-%m-%d}"}


def save_snapshot(data: Data, path, extra: dict[str, pd.DataFrame] | None = None) -> None:
    """Writes prices.csv.gz (long: symbol, date, OHLCV) and earnings.csv.gz to `path`."""
    from pathlib import Path
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    long = pd.concat([v.reset_index().assign(symbol=k) for k, v in sorted(data_series(data, extra).items())])
    long = long[["symbol", "date", "open", "high", "low", "close", "volume"]]
    long.to_csv(p / "prices.csv.gz", index=False, float_format=f"%.{PRICE_DECIMALS}f", compression="gzip")
    _earn_frame(data).to_csv(p / "earnings.csv.gz", index=False, compression="gzip")


def load_snapshot(path, extra_names=()) -> tuple[Data, dict[str, pd.DataFrame]]:
    """Inverse of save_snapshot. Returns (Data, extras) where extras are the series named in
    `extra_names` (e.g. 'SPY_LONG')."""
    from pathlib import Path

    from trading_sim.v2.collect import to_events
    p = Path(path)
    long = pd.read_csv(p / "prices.csv.gz", parse_dates=["date"])
    series = {}
    for sym, g in long.groupby("symbol", sort=True):
        df = g.drop(columns="symbol").set_index("date").dropna(axis=1, how="all")
        series[sym] = canonical_ohlcv(df)
    earn = pd.read_csv(p / "earnings.csv.gz")
    earnings = {}
    for t, g in earn.groupby("ticker", sort=True):
        g = g.astype(object).where(g.notna(), None)
        earnings[t] = to_events(t, g)
    names_extra = set(extra_names)
    sectors = {e: series[e]["close"] for e in U.SECTOR_ETFS if e in series}
    skip = {"SPY", U.VIX, *sectors, *names_extra}
    data = Data(hist={k: v for k, v in series.items() if k not in skip}, spy=series["SPY"],
                vix=series[U.VIX]["close"], sectors=sectors, earnings=earnings)
    return data, {k: series[k] for k in names_extra if k in series}

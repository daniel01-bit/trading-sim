"""Backtest of the v3 core rules (docs/v3-core-design.md). Writes report.md, summary.json, daily
returns, and the exact data used, so a rerun with --data gives the same numbers.

Usage:
    python scripts/backtest_core.py --out out                       # download (needs internet)
    python scripts/backtest_core.py --out out --data <run>/data     # rerun on saved data
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from trading_sim.core import engine as E
from trading_sim.core import rules as R
from trading_sim.core.data import IRX, fetch_closes, fetch_french
from trading_sim.v2 import universe as U
from trading_sim.v2.trades import holm

PERIODS = {"full": None, "2017-on": "2017-01-01", "2022-on": "2022-01-01"}
N_TESTS = 40
N_RANDOM = 100
STOCK_START = "2014-01-01"
LONG_END = "1998-12-31"


def load(args) -> dict[str, pd.DataFrame]:
    names = ("etf", "stocks", "french")
    if args.data:
        return {n: pd.read_csv(Path(args.data) / f"{n}.csv.gz", index_col=0, parse_dates=True) for n in names}
    data = {"etf": fetch_closes([*R.ETFS, IRX]), "stocks": fetch_closes(U.all_tickers(), start=STOCK_START),
            "french": fetch_french()}
    d = Path(args.out) / "data"
    d.mkdir(parents=True, exist_ok=True)
    for n, df in data.items():
        df.index.name = "date"
        df.to_csv(d / f"{n}.csv.gz", float_format="%.8f", compression={"method": "gzip", "mtime": 0})
    args.data = str(d)
    return load(args)  # always run on what was saved


def cut(s: pd.Series, start: str | None) -> pd.Series:
    return s if start is None else s.loc[start:]


def judge(ret, bench, cash, turnover) -> dict:
    out = {}
    for name, start in PERIODS.items():
        r, b = cut(ret, start), cut(bench, start)
        out[name] = {"rule": E.stats(r, cash, turnover), "bench": E.stats(b, cash),
                     "cagr_at_bench_vol": E.cagr_at_vol(r, b, cash)}
    out["test"] = E.sharpe_diff_test(ret, bench, cash)
    out["better_sharpe"] = all(out[p]["rule"]["sharpe"] > out[p]["bench"]["sharpe"] for p in PERIODS)
    out["more_money"] = all(out[p]["rule"]["cagr"] > out[p]["bench"]["cagr"] for p in PERIODS)
    return out


def random_control(tg: pd.DataFrame, closes: pd.DataFrame, cash: pd.Series, n: int = N_RANDOM) -> pd.DataFrame:
    """Portfolios that swap as many names as the rule, on the same dates, chosen at random."""
    ok = (closes.notna() & closes.shift(R.YEAR).notna()).reindex(tg.index)
    rows = []
    for seed in range(1, n + 1):
        rng = np.random.default_rng(seed)
        held: list[str] = []
        prev: set[str] = set()
        out = {}
        for d in tg.index:
            now = set(tg.columns[tg.loc[d] > 0])
            swaps = len(prev - now)
            keep = [held[i] for i in rng.permutation(len(held))[: max(0, len(held) - swaps)]]
            pool = [t for t in tg.columns if ok.at[d, t] and t not in keep]
            held = keep + list(rng.choice(pool, size=len(now) - len(keep), replace=False))
            prev = now
            out[d] = {t: 1.0 / R.STOCK_HOLD for t in held}
        w = R._frame(out, list(tg.columns))
        s = E.stats(E.simulate(w, closes, cash).returns, cash)
        rows.append({"seed": seed, "cagr": s["cagr"], "sharpe": s["sharpe"], "max_drawdown": s["max_drawdown"]})
    return pd.DataFrame(rows)


def pct(x, d=1):
    return "-" if x is None or not np.isfinite(x) else f"{x * 100:.{d}f}%"


def table(res: dict, period: str, bench: str) -> list[str]:
    out = [f"| rule | from | CAGR | {bench} CAGR | Sharpe | {bench} Sharpe | max DD | {bench} max DD | turnover/yr | CAGR at {bench} volatility |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for n, v in res.items():
        a, b = v[period]["rule"], v[period]["bench"]
        out.append(f"| `{n}` | {a['start']} | {pct(a['cagr'])} | {pct(b['cagr'])} | {a['sharpe']:.2f} | {b['sharpe']:.2f} | "
                   f"{pct(a['max_drawdown'])} | {pct(b['max_drawdown'])} | {a['turnover']:.1f}x | {pct(v[period]['cagr_at_bench_vol'])} |")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--data", default="")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    data = load(args)
    sha = hashlib.sha256(b"".join((Path(args.data) / f"{n}.csv.gz").read_bytes() for n in ("etf", "stocks", "french"))).hexdigest()

    etf = data["etf"][data["etf"]["SPY"].notna()]
    cash = E.cash_returns(etf[IRX].dropna(), etf.index)
    daily, res_e, res_s, res_l, controls = {}, {}, {}, {}, {}
    for n in R.ETF_RULES:
        sim = E.simulate(R.targets(n, etf, cash), etf, cash)
        bench = E.buy_and_hold(etf["SPY"], sim.returns.index[0])
        res_e[n], daily[n] = judge(sim.returns, bench, cash, sim.turnover), sim.returns
    daily["SPY"] = E.buy_and_hold(etf["SPY"], min(s.index[0] for s in daily.values()))

    st = data["stocks"].reindex(etf.index).loc[STOCK_START:]
    sc = cash.reindex(st.index)
    for n in R.STOCK_RULES:
        tg = R.targets(n, st, sc, U.SECTOR_ETF)
        sim = E.simulate(tg, st, sc)
        live = (st.notna() & st.shift(R.YEAR).notna()).reindex(tg.index).astype(float)
        ew = E.simulate(live.div(live.sum(axis=1), axis=0), st, sc).returns
        res_s[n] = judge(sim.returns, ew, sc, sim.turnover)
        res_s[n]["spy_full"] = E.stats(E.buy_and_hold(etf["SPY"], sim.returns.index[0]), sc)
        ctl = random_control(tg, st, sc)
        ctl.to_csv(out / f"random_{n}.csv", index=False)
        controls[n] = {"seeds_at_least_rule": int((ctl["sharpe"] >= res_s[n]["full"]["rule"]["sharpe"]).sum()),
                       "median_sharpe": float(ctl["sharpe"].median()), "median_cagr": float(ctl["cagr"].median()),
                       "max_cagr": float(ctl["cagr"].max())}
        daily[n] = sim.returns
        daily["EW70"] = ew

    fr = data["french"].loc[:LONG_END]
    ind = [c for c in fr.columns if c not in ("MKT", "RF")]
    lv = (1.0 + fr[["MKT", *ind]].fillna(0.0)).cumprod()
    fc = fr["RF"].fillna(0.0)
    for n, tg in {"core_vol": R.core_vol(lv, fc, "MKT"), "core_trend": R.core_trend(lv, fc, "MKT"),
                  "sector_mom": R.sector_mom(lv, fc, tuple(ind))}.items():
        sim = E.simulate(tg, lv, fc)
        b = E.buy_and_hold(lv["MKT"], sim.returns.index[0])
        res_l[n] = {"full": {"rule": E.stats(sim.returns, fc, sim.turnover), "bench": E.stats(b, fc),
                             "cagr_at_bench_vol": E.cagr_at_vol(sim.returns, b, fc)},
                    "test": E.sharpe_diff_test(sim.returns, b, fc)}

    allr = {**res_e, **res_s}
    adj = holm({n: v["test"]["p"] for n, v in allr.items()}, m=N_TESTS)
    for n, v in allr.items():
        v["p_holm"] = adj[n]
        v["proven"] = bool(v["better_sharpe"] and adj[n] < 0.05
                           and (n not in controls or controls[n]["seeds_at_least_rule"] <= 5))
    yes = lambda b: "yes" if b else "no"  # noqa: E731
    lines = ["# v3 core rules: backtest", "", f"Data to {etf.index[-1].date()}, sha256 `{sha}`. Rules: docs/v3-core-design.md,",
             "committed before this run. Cost 0.3% per side; idle cash earns T-bills; Sharpe is over T-bills.", "",
             "## Verdicts", "",
             "| rule | benchmark | better Sharpe in all 3 periods | more money in all 3 periods | Sharpe difference [95%] | p | p (Holm, 40) | proven |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for n, v in allr.items():
        x = v["test"]
        lines.append(f"| `{n}` | {'EW 70 stocks' if n in res_s else 'SPY'} | {yes(v['better_sharpe'])} | {yes(v['more_money'])} | "
                     f"{x['diff']:+.2f} [{x['lo']:+.2f}, {x['hi']:+.2f}] | {x['p']:.3f} | {v['p_holm']:.3f} | {yes(v['proven'])} |")
    for p in PERIODS:
        lines += ["", f"## ETF rules, {p}", "", *table(res_e, p, "SPY")]
    for p in PERIODS:
        lines += ["", f"## Stock rules, {p} (survivorship-biased universe)", "", *table(res_s, p, "EW70")]
    lines += ["", "### 100 random portfolios with the same swaps", "",
              "| rule | rule CAGR | rule Sharpe | random median CAGR | random max CAGR | random median Sharpe | seeds >= rule (Sharpe) | SPY CAGR |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for n, c in controls.items():
        f = res_s[n]["full"]["rule"]
        lines.append(f"| `{n}` | {pct(f['cagr'])} | {f['sharpe']:.2f} | {pct(c['median_cagr'])} | {pct(c['max_cagr'])} | "
                     f"{c['median_sharpe']:.2f} | {c['seeds_at_least_rule']} of {N_RANDOM} | {pct(res_s[n]['spy_full']['cagr'])} |")
    lines += ["", f"## Long check on French data, to {LONG_END} (survivorship-free)", "", *table(res_l, "full", "market"), "",
              "| rule | Sharpe difference [95%] | p |", "| --- | --- | --- |"]
    for n, v in res_l.items():
        x = v["test"]
        lines.append(f"| `{n}` | {x['diff']:+.2f} [{x['lo']:+.2f}, {x['hi']:+.2f}] | {x['p']:.3f} |")
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "summary.json").write_text(json.dumps({"data_sha256": sha, "data_end": str(etf.index[-1].date()), "etf": res_e,
                                                  "stocks": res_s, "controls": controls, "long": res_l}, indent=1), encoding="utf-8")
    pd.DataFrame(daily).to_csv(out / "daily.csv.gz", float_format="%.8f", compression="gzip")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Walk-forward backtest of the v2 price sources; writes a Markdown report and CSVs.

Usage:
    python scripts/backtest_v2.py --out backtest_out
    python scripts/backtest_v2.py --out backtest_out --tickers AAPL,MSFT,CROX   # quick run

Needs internet (yfinance). Runs on GitHub Actions (.github/workflows/backtest.yml).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

import pandas as pd


def fmt(x, pct=False, d=3):
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "-"
    return f"{x * 100:.{max(0, d - 1)}f}%" if pct else f"{x:.{d}f}"


def ci(row, k, pct=False, d=3):
    return f"{fmt(row.get(k), pct, d)} [{fmt(row.get(k + '_lo'), pct, d)}, {fmt(row.get(k + '_hi'), pct, d)}]"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="backtest_out")
    ap.add_argument("--tickers", default="")
    ap.add_argument("--start", default="2014-01-01")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    from trading_sim.v2 import backtest as B
    from trading_sim.v2 import collect
    from trading_sim.v2 import universe as U
    from trading_sim.v2.trades import trade_summary

    t0 = time.time()
    tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()] or U.all_tickers()
    hist, missing = {}, []
    for t in tickers:
        try:
            hist[t] = collect.fetch_history(t, args.start)
        except Exception as exc:
            missing.append(f"{t} ({exc})")
    spy = collect.fetch_history("SPY", args.start)
    vix = collect.fetch_history(U.VIX, args.start)["close"]
    sectors = {}
    for e in U.SECTOR_ETFS:
        try:
            sectors[e] = collect.fetch_history(e, args.start)["close"]
        except Exception as exc:
            missing.append(f"{e} ({exc})")
    earnings, no_earn = {}, []
    for t in hist:
        try:
            earnings[t] = collect.to_events(t, collect.fetch_earnings(t, limit=100))
        except Exception as exc:
            no_earn.append(t)
            logging.warning("earnings %s: %s", t, exc)
    data = B.Data(hist=hist, spy=spy, vix=vix, sectors=sectors, earnings={k: v for k, v in earnings.items() if v})
    logging.info("data loaded in %.0fs", time.time() - t0)

    preds, feats = B.predictions(data)
    scored = B.add_scores(preds)
    scored.to_csv(out / "predictions.csv.gz", index=False, compression="gzip")

    lines = ["# v2 walk-forward backtest (with the 2026-12-13 review follow-ups)", "",
             f"Run {pd.Timestamp.now('UTC'):%Y-%m-%d %H:%M} UTC. Rules: docs/v2-design.md (fixed before this run).",
             f"Tickers with data: {len(hist)} ({sum(U.cap_bucket(t) == 'large' for t in hist)} large, "
             f"{sum(U.cap_bucket(t) == 'mid' for t in hist)} mid). Missing: {', '.join(missing) or 'none'}.",
             f"Earnings dates found for {len(data.earnings)} tickers (earliest "
             f"{min((min(e.when.date() for e in v) for v in data.earnings.values()), default='-')}).",
             f"Test period {scored['as_of'].min():%Y-%m-%d} to {scored['as_of'].max():%Y-%m-%d}. "
             "Intervals are 95% block bootstrap (10-session blocks).", ""]
    summary = {}
    for cap_name, cap_mask in [("all", None), ("large", "large"), ("mid", "mid")]:
        for per, pm in B.period_mask(scored).items():
            g = scored[pm] if cap_mask is None else scored[pm & (scored["cap"] == cap_mask)]
            if g.empty:
                continue
            dt = B.direction_table(g)
            cs = B.cross_section_table(g)
            dt.to_csv(out / f"direction_{cap_name}_{per}.csv", index=False)
            cs.to_csv(out / f"cross_section_{cap_name}_{per}.csv", index=False)
            summary[f"{cap_name}/{per}"] = {"direction": dt.to_dict("records"), "cross_section": cs.to_dict("records")}
            lines += [f"## Direction, {cap_name} caps, {per}", "",
                      "| source | n | Brier | skill vs always_up | hit rate | hit vs SPY | mean excess vs SPY (5d) | active |",
                      "| --- | --- | --- | --- | --- | --- | --- | --- |"]
            order = ["quant_5d", "earnings_drift", "reversal", "follow_spy", "always_up", "random"]
            for src in order:
                r = dt[dt["source"] == src]
                if r.empty:
                    continue
                r = r.iloc[0].to_dict()
                lines.append(f"| {src} | {r['n']} | {fmt(r['brier'], d=4)} | {ci(r, 'bss_vs_always_up', d=4)} "
                             f"| {ci(r, 'hit_rate', True)} | {ci(r, 'hit_vs_spy', True)} | {ci(r, 'mean_excess', True)} "
                             f"| {fmt(r['share_active'], True, 2)} |")
            lines += ["", "| source | rank IC | top fifth - bottom fifth (5d) | top fifth - all (5d) |", "| --- | --- | --- | --- |"]
            for r in cs.to_dict("records"):
                lines.append(f"| {r['source']} | {ci(r, 'rank_ic', d=4)} | {ci(r, 'top_minus_bottom', True)} | {ci(r, 'top_minus_all', True)} |")
            lines.append("")

    lines += ["## Trades (planner + triple barrier, 0.2% round trip, max 10 positions)", ""]
    for label, seed in [("quant_5d", None), ("control: random names, same rules", 7)]:
        tr, daily = B.simulate_portfolio(data, scored, feats, control_seed=seed)
        name = "quant" if seed is None else "control"
        tr.to_csv(out / f"trades_{name}.csv", index=False)
        daily.to_csv(out / f"daily_{name}.csv")
        ps = B.portfolio_stats(daily, spy, tr)
        summary[f"trades/{name}"] = {"portfolio": ps, "trades": {}}
        lines += [f"### {label}", "", "| slice | trades | expectancy (R) | mean return | win rate | avg hold | exits |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
        for per, pm in (B.period_mask(tr).items() if not tr.empty else []):
            for cap in ("all", "large", "mid"):
                g = tr[pm] if cap == "all" else tr[pm & (tr["cap"] == cap)]
                s = trade_summary(g)
                summary[f"trades/{name}"]["trades"][f"{per}/{cap}"] = s
                if s["n"] == 0:
                    continue
                exits = ", ".join(f"{k[5:]} {v}" for k, v in s.items() if k.startswith("exit_"))
                lines.append(f"| {per} {cap} | {s['n']} | {fmt(s['expectancy_r'])} | {fmt(s['mean_ret'], True)} "
                             f"| {fmt(s['win_rate'], True, 2)} | {s['avg_hold_days']:.1f} | {exits} |")
        lines += ["", f"Portfolio: CAGR {fmt(ps['cagr'], True)}, max drawdown {fmt(ps['max_drawdown'], True)}, "
                  f"Sharpe {fmt(ps['sharpe'], d=2)}, average exposure {fmt(ps['avg_exposure'], True)}. "
                  f"SPY buy-and-hold: CAGR {fmt(ps['spy_cagr'], True)}, max drawdown {fmt(ps['spy_max_drawdown'], True)}; "
                  f"SPY at the same average exposure: CAGR {fmt(ps['spy_same_exposure_cagr'], True)}, "
                  f"max drawdown {fmt(ps['spy_same_exposure_max_dd'], True)}.", ""]

    # ---- review follow-ups (docs/v2-design.md s.9) ----
    all_all = scored[B.period_mask(scored)["all"]]
    sig = B.significance_table(all_all)
    sig.to_csv(out / "significance.csv", index=False)
    summary["significance"] = sig.to_dict("records")
    lines += ["## Multiple testing (all caps, whole period)", "",
              f"{B.N_SOURCES_TRIED} sources tried so far x {B.TESTS_PER_SOURCE} tests = "
              f"{B.N_SOURCES_TRIED * B.TESTS_PER_SOURCE} tests; Holm-adjusted p must be < 0.05. "
              "p is one-sided (block bootstrap, 10-session blocks).", "",
              "| source | test | estimate | p | p (Holm) | passes |", "| --- | --- | --- | --- | --- | --- |"]
    for r in sig.to_dict("records"):
        lines.append(f"| {r['source']} | {r['test']} | {r['estimate']:.5f} | {r['p']:.4f} | {r['p_holm']:.4f} | "
                     f"{'yes' if r['passes_0.05_holm'] else 'no'} |")
    lines += ["", "## Long-only, net of a 0.6% round trip (0.3% per side, Thai retail)", "",
              "Top fifth by prob, held 5 days, every date. Mean per 5-day holding.", "",
              "| source | top - universe, gross | top - universe, net | top - SPY, net |", "| --- | --- | --- | --- |"]
    for src in ("quant_5d", "reversal"):
        r = B.long_only_net(all_all, src)
        summary[f"long_only_net/{src}"] = r
        if r:
            lines.append(f"| {src} | {ci(r, 'top_minus_universe_gross', True)} | {ci(r, 'top_minus_universe_net', True)} "
                         f"| {ci(r, 'top_minus_spy_net', True)} |")
    lines.append("")

    lines += ["## quant_5d_hold60 (time stop 60 sessions instead of 10)", ""]
    for label, seed in [("quant_5d_hold60", None), ("control: random names, 60 sessions", 7)]:
        tr, daily = B.simulate_portfolio(data, scored, feats, control_seed=seed, max_hold=B.HOLD60)
        name = "hold60" if seed is None else "hold60_control"
        tr.to_csv(out / f"trades_{name}.csv", index=False)
        ps = B.portfolio_stats(daily, spy, tr)
        s_all = trade_summary(tr)
        summary[f"trades/{name}"] = {"portfolio": ps, "trades": s_all}
        lines.append(f"- **{label}:** {s_all.get('n', 0)} trades, expectancy {fmt(s_all.get('expectancy_r'))} R, "
                     f"mean {fmt(s_all.get('mean_ret'), True)}, win {fmt(s_all.get('win_rate'), True, 2)}, "
                     f"hold {s_all.get('avg_hold_days', float('nan')):.1f} sessions. Book: CAGR {fmt(ps['cagr'], True)}, "
                     f"max DD {fmt(ps['max_drawdown'], True)}, Sharpe {fmt(ps['sharpe'], d=2)}, exposure "
                     f"{fmt(ps['avg_exposure'], True)}; SPY at the same exposure: CAGR {fmt(ps['spy_same_exposure_cagr'], True)}, "
                     f"max DD {fmt(ps['spy_same_exposure_max_dd'], True)}.")
    lines.append("")

    spy_long = collect.fetch_history("SPY", "1993-01-01")
    lines += ["## SPY overlays (cash at 0%, 0.3% per side on every change)", "",
              "| rule | period | CAGR | max DD | vol | Sharpe | SPY CAGR | SPY max DD | SPY vol | SPY Sharpe |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for kind in ("spy_vol_target", "spy_sma200"):
        ov = B.spy_overlay(spy_long, kind)
        ov.to_csv(out / f"overlay_{kind}.csv")
        for per, (a, b) in {"2000-on": ("2000-01-01", None), "2017-on": ("2017-01-01", None),
                            "2022-on": ("2022-01-01", None)}.items():
            st = B.overlay_stats(ov["ret"], spy_long["close"], pd.Timestamp(a), None if b is None else pd.Timestamp(b))
            summary[f"overlay/{kind}/{per}"] = st
            r, m = st["rule"], st["spy_buy_hold"]
            lines.append(f"| {kind} | {per} | {fmt(r['cagr'], True)} | {fmt(r['max_drawdown'], True)} | {fmt(r['vol'], True)} "
                         f"| {fmt(r['sharpe'], d=2)} | {fmt(m['cagr'], True)} | {fmt(m['max_drawdown'], True)} "
                         f"| {fmt(m['vol'], True)} | {fmt(m['sharpe'], d=2)} |")
        lines.append(f"| {kind} | avg exposure 2000-on | {fmt(ov.loc['2000-01-01':, 'exposure'].mean(), True)} | | | | | | | |")
    lines.append("")

    lines += ["## Caveats", "",
              "- Survivorship bias: tickers are today's names; failed or delisted names are missing. It flatters "
              "every source equally, but flatters long-only trade results and the mid caps most.",
              "- news_event, council and combined_v2 need live news; they are not in this backtest.",
              "- Earnings dates come from yfinance and may not cover the whole period; where missing, the "
              "earnings rule (no entry within 14 days of a report) could not apply.",
              "- The legacy trend quant is not re-run here (it already records forward).",
              f"- Runtime {time.time() - t0:.0f}s."]
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, default=str, indent=1), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

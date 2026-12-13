# v2 backtest, 2026-12-13 (third run): 20-seed random control + dataset hash

Run `20261213T0755Z` on the `backtest-results` branch, commit 4058ecc. Rules: docs/v2-design.md
(s.10 added before this run; no rule changed). Fresh yfinance download, last date 2026-12-11.

**Dataset sha256 `9bdaa5c292a5eadb30512ac968832695e1cddbb455239ac71d8813e93645b48e`.** The data is
saved in `runs/20261213T0755Z/data_snapshot/`; rerun with the backtest workflow's `snapshot_run`
input (or `--data`) to get these numbers again.

## Why the earlier runs differed

The 2026-12-13 runs downloaded fresh data each time (Yahoo revises adjusted prices and earnings
dates) and the control used one seed. Quant book CAGR: 3.7% (run 1), 4.3% (run 2), 3.6% (this
run). Earlier runs have no saved data, so their exact numbers cannot be rebuilt; from now on each
can.

## Quant vs 20 random-name controls (seeds 1-20, same eligible set, count and exits)

10-session book:

| metric | quant | control median | control 10th-90th pct | control min-max | seeds >= quant |
| --- | --- | --- | --- | --- | --- |
| CAGR | 3.64% | 4.18% | 1.91% to 6.45% | 1.62% to 8.59% | 11 of 20 |
| Sharpe | 0.335 | 0.369 | 0.207 to 0.528 | 0.187 to 0.681 | 11 of 20 |
| max drawdown | -26.20% | -26.79% | -31.98% to -23.67% | -36.34% to -21.44% | 9 of 20 |
| expectancy R | 0.033 | 0.039 | 0.021 to 0.055 | 0.020 to 0.071 | 11 of 20 |

`quant_5d_hold60` (60-session time stop):

| metric | quant | control median | control 10th-90th pct | control min-max | seeds >= quant |
| --- | --- | --- | --- | --- | --- |
| CAGR | 4.70% | 5.68% | 3.63% to 8.65% | 2.24% to 9.41% | 14 of 20 |
| Sharpe | 0.414 | 0.472 | 0.329 to 0.675 | 0.232 to 0.730 | 14 of 20 |
| max drawdown | -24.93% | -26.80% | -31.09% to -21.84% | -33.81% to -20.78% | 6 of 20 |
| expectancy R | 0.047 | 0.060 | 0.044 to 0.081 | 0.028 to 0.094 | 15 of 20 |

SPY at the same average exposure: CAGR 10.2% (10-session), 10.4% (hold60).

## Reading (pre-registered bar: at most 1 of 20 seeds reaches quant)

- quant_5d picks no better than random names from the same list. Its CAGR sits in the middle of
  the 20 controls; random picking alone spans 1.6% to 8.6% a year, so a single-seed comparison
  (the old control) could show either side by luck. The earlier verdict (no edge) stands, now
  with a proper range.
- The hold60 variant is also inside the control range, below its median.
- Everything else in the report is consistent with run 2: quant_5d rank IC -0.002 (Holm p 1.0);
  reversal rank IC +0.016 still passes Holm (p 0.016) but is not profitable long-only after costs.

## Reproducibility check

Run `20261213T0829Z` reran on this run's saved data (`snapshot_run=20261213T0755Z`): same dataset
sha256, and report.md, predictions.csv.gz and control_seeds.csv are byte-identical (apart from the
run time line).

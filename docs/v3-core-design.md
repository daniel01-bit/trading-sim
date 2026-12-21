# v3 "core" portfolio: design and pre-registration

Written 2026-12-21, committed **before** any of these rules was run on any data. The owner lifted
the source freeze that day and asked for the version most likely to make real money. The existing
sources keep recording unchanged; v3 adds a separate layer (`src/trading_sim/core/`, `data/core.db`).

## Why a different kind of rule

The v2 results say what does not work: 5-10 day trades in liquid US stocks. The one real signal
(reversal) earns ~0.09% per trade and costs 0.6% to trade. So v3 changes the economics first:

- hold for months, not days (turnover ~1-3x a year instead of ~30x);
- use rules with decades of published evidence, not a new fit to our own 10 years;
- earn the T-bill rate on idle cash (every earlier backtest gave cash 0%);
- use ETFs where possible. ETFs have almost no survivorship bias, unlike today's 70 stocks;
- charge 0.3% per side (commission + FX for a Thai account) everywhere.

## Common conventions

- Prices: dividend-adjusted daily closes. Decide on the close of day t, trade at the close of t+1.
- Monthly rules decide on the last session of each month. Weights drift between trades.
- Long only, no leverage, weights sum to at most 1, the rest earns the 13-week T-bill (^IRX).
- Cost 0.3% of the traded value, each side. Buy-and-hold benchmarks pay one entry.
- "12-month return" = 252 sessions; one month = 21 sessions.

## Rules (8, nothing tuned)

| Name | Rule | Source of the idea |
| --- | --- | --- |
| `core_vol` | SPY at min(1, 15% / 20-day realized vol), changed only when it moves > 0.10. Same constants as `spy_vol_target`, but cash earns T-bills | Moreira & Muir 2017 |
| `core_trend` | SPY at the share of {3, 6, 9, 12}-month returns that beat T-bills over the same window (0, 25, ... 100%), monthly | Moskowitz, Ooi & Pedersen 2012 |
| `core_gtaa` | 20% each in SPY, EFA, IEF, DBC, VNQ; each held only if its month-end close > its 10-month average of month-end closes, else T-bills | Faber 2007 |
| `core_dual` | If SPY's 12-month return beats T-bills, hold the better of SPY and EFA over 12 months; else IEF. Monthly | Antonacci 2014 |
| `sector_mom` | Rank the 9 original sector SPDRs by 12-1 month return. Hold 3 equally; replace a holding only when it falls out of the top 5. A holding whose 12-month return is below T-bills goes to T-bills. Monthly | Moskowitz & Grinblatt 1999 |
| `stock_mom` | From the 70 stocks: hold 10 equally, best 12-1 month return; replace only when out of the top 20. Max 3 per sector. Monthly | Jegadeesh & Titman 1993 |
| `stock_multi` | As `stock_mom`, ranked by the average rank of 12-1 month return, low 60-day volatility, closeness to the 52-week high, and low last-month return | the four best-known price anomalies, equal weight |
| `core_blend` | One third each of `core_vol`, `sector_mom` and `core_gtaa`, re-set to thirds monthly | fixed here, before results |

## Benchmarks

- ETF rules: SPY buy-and-hold.
- Stock rules: the same 70 stocks, equal weight, monthly (same survivorship bias), **and** 100
  random portfolios that replace the same number of names on the same dates. SPY is shown too, but
  beating SPY with today's winners proves nothing.

## Verdict rules

Periods: full history of each rule, 2017-on and 2022-on.

1. **Better risk-adjusted:** Sharpe (over T-bills) above the benchmark in all three periods.
2. **Makes more money:** CAGR above the benchmark in all three periods.
3. **Proven:** (1), and the full-period Sharpe difference has a Holm-adjusted one-sided p < 0.05
   (paired circular block bootstrap, 21-session blocks) over 40 tests: the 32 earlier ones plus
   these 8. For stock rules, also at most 5 of 100 random portfolios reach its Sharpe.
4. Reported, not judged: drawdown, turnover, and the return the rule would have had at the
   benchmark's volatility.

**Long check on data the ETFs do not cover:** `core_vol` and `core_trend` on the US market factor,
and `sector_mom` on the 12 Fama-French industries, from 1927 to 1998 (before the sector ETFs
existed), from Kenneth French's data library, same constants. It is survivorship-free. Costs were higher
then; we still charge 0.3%.

## What gets shown as the main plan

`core_blend` is the main paper portfolio because it was chosen here, not because it wins. The
dashboard shows every rule's verdict next to it. If `core_blend` does not make more money than SPY,
the dashboard must say so and say that SPY buy-and-hold earned more.

## Forward record

Each daily run stores each rule's target weights for that session in `data/core.db` (first write
wins) and marks the paper portfolios to market from the first recorded day. A rule change needs a
new name and a new row in docs/strategies-tried.md.

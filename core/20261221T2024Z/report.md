# v3 core rules: backtest

Data to 2026-12-21, sha256 `e02d9b821c7a1224d89c2092f7e2ea47e4e850470d510d6c8af53abb6616b61c`. Rules: docs/v3-core-design.md,
committed before this run. Cost 0.3% per side; idle cash earns T-bills; Sharpe is over T-bills.

## Verdicts

| rule | benchmark | better Sharpe in all 3 periods | more money in all 3 periods | Sharpe difference [95%] | p | p (Holm, 40) | proven |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `core_vol` | SPY | no | no | +0.02 [-0.09, +0.14] | 0.328 | 1.000 | no |
| `core_trend` | SPY | no | no | +0.05 [-0.15, +0.27] | 0.311 | 1.000 | no |
| `core_gtaa` | SPY | no | no | -0.20 [-0.54, +0.15] | 0.847 | 1.000 | no |
| `core_dual` | SPY | no | no | -0.07 [-0.34, +0.21] | 0.692 | 1.000 | no |
| `sector_mom` | SPY | no | no | +0.02 [-0.22, +0.24] | 0.411 | 1.000 | no |
| `core_blend` | SPY | no | no | -0.00 [-0.20, +0.21] | 0.491 | 1.000 | no |
| `stock_mom` | EW 70 stocks | no | yes | -0.08 [-0.42, +0.21] | 0.680 | 1.000 | no |
| `stock_multi` | EW 70 stocks | no | no | -0.26 [-0.58, +0.03] | 0.947 | 1.000 | no |

## ETF rules, full

| rule | from | CAGR | SPY CAGR | Sharpe | SPY Sharpe | max DD | SPY max DD | turnover/yr | CAGR at SPY volatility |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `core_vol` | 1993-03-02 | 8.9% | 10.6% | 0.53 | 0.50 | -43.1% | -55.2% | 1.4x | 11.1% |
| `core_trend` | 1994-02-01 | 8.9% | 10.6% | 0.55 | 0.50 | -27.5% | -55.2% | 1.5x | 11.7% |
| `core_gtaa` | 2006-12-01 | 4.0% | 10.6% | 0.34 | 0.53 | -14.8% | -55.2% | 2.0x | 6.4% |
| `core_dual` | 2003-08-01 | 8.5% | 11.0% | 0.49 | 0.56 | -33.7% | -55.2% | 2.9x | 9.5% |
| `sector_mom` | 2000-01-03 | 7.7% | 8.1% | 0.42 | 0.40 | -30.3% | -55.2% | 2.6x | 8.5% |
| `core_blend` | 2006-12-01 | 7.3% | 10.6% | 0.53 | 0.53 | -20.7% | -55.2% | 2.1x | 10.6% |

## ETF rules, 2017-on

| rule | from | CAGR | SPY CAGR | Sharpe | SPY Sharpe | max DD | SPY max DD | turnover/yr | CAGR at SPY volatility |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `core_vol` | 2017-01-03 | 11.5% | 14.4% | 0.71 | 0.70 | -18.4% | -33.7% | 1.3x | 14.8% |
| `core_trend` | 2017-01-03 | 9.1% | 14.4% | 0.54 | 0.70 | -27.5% | -33.7% | 1.4x | 11.2% |
| `core_gtaa` | 2017-01-03 | 5.3% | 14.4% | 0.43 | 0.70 | -9.3% | -33.7% | 2.1x | 9.0% |
| `core_dual` | 2017-01-03 | 7.4% | 14.4% | 0.36 | 0.70 | -33.7% | -33.7% | 3.4x | 7.7% |
| `sector_mom` | 2017-01-03 | 9.2% | 14.4% | 0.45 | 0.70 | -30.3% | -33.7% | 3.0x | 9.4% |
| `core_blend` | 2017-01-03 | 8.9% | 14.4% | 0.58 | 0.70 | -17.9% | -33.7% | 2.2x | 12.1% |

## ETF rules, 2022-on

| rule | from | CAGR | SPY CAGR | Sharpe | SPY Sharpe | max DD | SPY max DD | turnover/yr | CAGR at SPY volatility |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `core_vol` | 2022-01-03 | 8.5% | 10.6% | 0.38 | 0.44 | -18.4% | -24.5% | 1.2x | 9.5% |
| `core_trend` | 2022-01-03 | 7.7% | 10.6% | 0.37 | 0.44 | -12.7% | -24.5% | 1.4x | 9.3% |
| `core_gtaa` | 2022-01-03 | 3.2% | 10.6% | -0.07 | 0.44 | -9.3% | -24.5% | 2.4x | 1.0% |
| `core_dual` | 2022-01-03 | 4.3% | 10.6% | 0.10 | 0.44 | -23.8% | -24.5% | 4.4x | 4.2% |
| `sector_mom` | 2022-01-03 | 9.6% | 10.6% | 0.41 | 0.44 | -17.5% | -24.5% | 2.9x | 9.9% |
| `core_blend` | 2022-01-03 | 7.2% | 10.6% | 0.33 | 0.44 | -13.3% | -24.5% | 2.2x | 8.6% |

## Stock rules, full (survivorship-biased universe)

| rule | from | CAGR | EW70 CAGR | Sharpe | EW70 Sharpe | max DD | EW70 max DD | turnover/yr | CAGR at EW70 volatility |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `stock_mom` | 2015-02-02 | 28.3% | 24.2% | 0.94 | 1.02 | -44.3% | -37.2% | 3.7x | 22.0% |
| `stock_multi` | 2015-02-02 | 15.1% | 24.2% | 0.76 | 1.02 | -27.6% | -37.2% | 5.1x | 17.4% |

## Stock rules, 2017-on (survivorship-biased universe)

| rule | from | CAGR | EW70 CAGR | Sharpe | EW70 Sharpe | max DD | EW70 max DD | turnover/yr | CAGR at EW70 volatility |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `stock_mom` | 2017-01-03 | 28.4% | 24.6% | 0.90 | 1.00 | -44.3% | -37.2% | 3.7x | 22.1% |
| `stock_multi` | 2017-01-03 | 16.8% | 24.6% | 0.80 | 1.00 | -27.6% | -37.2% | 5.1x | 19.3% |

## Stock rules, 2022-on (survivorship-biased universe)

| rule | from | CAGR | EW70 CAGR | Sharpe | EW70 Sharpe | max DD | EW70 max DD | turnover/yr | CAGR at EW70 volatility |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `stock_mom` | 2022-01-03 | 25.6% | 18.8% | 0.78 | 0.74 | -33.5% | -24.3% | 3.8x | 19.9% |
| `stock_multi` | 2022-01-03 | 10.6% | 18.8% | 0.45 | 0.74 | -20.3% | -24.3% | 4.9x | 11.8% |

### 100 random portfolios with the same swaps

| rule | rule CAGR | rule Sharpe | random median CAGR | random max CAGR | random median Sharpe | seeds >= rule (Sharpe) | SPY CAGR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `stock_mom` | 28.3% | 0.94 | 21.9% | 30.6% | 0.87 | 30 of 100 | 13.3% |
| `stock_multi` | 15.1% | 0.76 | 21.8% | 31.8% | 0.85 | 82 of 100 | 13.3% |

## Long check on French data, to 1998-12-31 (survivorship-free)

| rule | from | CAGR | market CAGR | Sharpe | market Sharpe | max DD | market max DD | turnover/yr | CAGR at market volatility |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `core_vol` | 1926-07-28 | 9.7% | 10.1% | 0.55 | 0.47 | -66.7% | -84.1% | 0.8x | 11.5% |
| `core_trend` | 1927-06-01 | 8.9% | 9.9% | 0.54 | 0.46 | -47.2% | -84.1% | 1.5x | 11.3% |
| `sector_mom` | 1927-06-01 | 12.1% | 9.9% | 0.62 | 0.46 | -58.0% | -84.1% | 2.7x | 12.9% |

| rule | Sharpe difference [95%] | p |
| --- | --- | --- |
| `core_vol` | +0.08 [-0.00, +0.18] | 0.042 |
| `core_trend` | +0.08 [-0.09, +0.26] | 0.188 |
| `sector_mom` | +0.17 [-0.01, +0.36] | 0.042 |

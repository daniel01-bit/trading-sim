# trading-sim: what was tried, what failed, and why

13 December 2026, updated 21 December with v3. A short write-up for readers who want the result without the code.

## The question

Can a retail investor beat simply holding SPY with (a) LLM-read news, (b) rule-based price
signals, or (c) both, over 5 trading days to 3 months?

## How it was tested

- **One ledger, one scoring rule for every source.** Each source writes a probability that the
  stock rises over 5 sessions. It is scored from the **next open** (a signal made after the close
  cannot trade at that close), against SPY, after costs, with 95% block-bootstrap intervals.
- **Rules fixed before results.** Every rule and constant was committed before its first backtest
  or forward signal (`docs/v2-design.md`). Losers are logged too (`docs/strategies-tried.md`):
  16 sources so far, so the report applies Holm's correction over 32 tests.
- **Baselines that are hard to beat.** `always_up` (0.55 every day), `random`, and `follow_spy`
  (the same SPY-timing guess for every stock), plus, for trades, a control that buys random
  names from the same eligible set with the same exits.
- **Walk-forward backtest** 2017-2026 on 70 US stocks (30 large, 40 mid caps): the model is refit
  monthly on past data only, with a 5-session purge. News sources cannot be backtested (no
  historical headlines) and are measured forward from late Nov 2026.

## What failed

| Idea | Result |
| --- | --- |
| `quant_5d`: logistic model on ~25 price features | Brier no better than always_up; rank IC -0.002 (Holm p = 1). Its most confident days did rise more often, but the whole market rose those days: market timing, not stock picking |
| Trade plans (ATR targets and stops, 10-session hold) | 3.6% a year, max drawdown -26%, vs 10.2% for SPY at the same 71% exposure. 20 random-name controls with the same exits: median 4.2%, range 1.6% to 8.6%; 11 of 20 did at least as well |
| Same plans with a 60-session hold | Average hold only rose from 6.0 to 7.4 sessions because stops and targets still end most trades first. 5.6% a year vs 7.1% for random names and 10.4% for SPY at the same exposure |
| `earnings_drift` (follow the earnings reaction, mid caps included) | Mean excess +0.06% per 5 days, interval spans 0; probabilities too extreme |
| `spy_sma200` (SPY above its 200-day average, else cash) | Lower Sharpe than buy-and-hold in every period tested; whipsaws |

## What partly worked

- **Short-term reversal** (bet against yesterday's move vs SPY) ranks stocks a little better than
  chance: rank IC +0.016, which survives Holm over 32 tests. But the edge is ~0.09% per 5 days for
  the top fifth vs the universe, before costs. After a realistic 0.3% per side (commission + FX
  for a Thai account) it is **-0.51%** per 5 days. Real, but not tradable at retail cost.
- **Volatility targeting on SPY** (scale exposure to 15% volatility, no leverage) had a higher
  Sharpe than buy-and-hold in all three test periods (since 2000: 0.55 vs 0.49) and a much smaller
  worst drawdown (-44% vs -55%), at a lower return (6.6% vs 7.9% a year since 2000). After 2022 the
  Sharpe gain is tiny (0.62 vs 0.61). It manages risk; it does not add return.

## v3: does holding for months help? (21 December)

Eight slow rules, fixed before the run, tested at 0.3% per side (`docs/backtests/2026-12-21-v3-core.md`).
None is proven better than its benchmark, and no ETF rule made more money than SPY.

- **The main portfolio** (`core_blend`) made 7.3% a year vs 10.6% for SPY since December 2006, with the
  same Sharpe (0.53) and a worst drop of -21% vs -55%. Since 2017 it lags on Sharpe too (0.58 vs 0.70).
- **Stock momentum** made 28.3% vs 24.2% for the average of the same 70 stocks. It took more risk, the
  list is today's winners, and 30 of 100 random portfolios had a Sharpe at least as high.
- **1927-1998 data** without survivorship bias leans the same way for two rules (volatility scaling and
  sector momentum, raw p 0.042 each), which is a reason to keep recording them, not proof.

For someone who wants the most money, holding SPY was the better choice in this test. The slow rules suit
someone who would sell in a -55% fall.

## Why, most likely

1. **Large and liquid US stocks are hard to forecast over days** with public price data. The only
   signal found (reversal) is small and costs more to trade than it earns.
2. **The exits, not the signal, drove the trade results.** Tight ATR targets cut winners in a
   rising market; quant picks and random picks ended up in the same place.
3. **Costs dominate short holds.** Turning over a book every 5-10 days at 0.6% a round trip costs
   more than any edge measured here.

## Honest caveats

- Survivorship bias: the backtest uses today's names, which flatters long-only results.
- One random-control run moved from 2.8% to 4.4% a year between two data pulls, so a single
  control run is noisy. The control now runs with 20 seeds (range 1.6% to 8.6% a year) and each
  run saves and hashes its data, so a rerun gives the same numbers
  (docs/backtests/2026-12-13c-v2-20-seed-control.md).
- A scoring bug was found and fixed on 13 Dec: short signals were compared with long SPY, so a
  falling market was credited twice. Old values are kept for audit.
- The news sources (council, news_event) have only days of forward data. Their verdict waits for
  the 3-month review (~8 Mar 2027). v3 was added on 21 Dec after the owner lifted the freeze; it
  records separately and changes no earlier source's rules.

## What this project demonstrates

Pre-registration, a single ledger for every idea, tradable-return scoring, strong baselines and
controls, block-bootstrap intervals, a multiple-testing correction, and reporting "no edge found"
when that is what the data says.

# Strategies tried

Every forecasting idea that has been run forward or backtested in this project, losers included.
If 20 ideas are tested at the 5% level, there is a ~64% chance that at least one looks like it
"passes" by luck. Knowing the full count is what lets the report raise the bar to match.

Add a row **before** a new source starts recording, and never delete a row.

## Recorded forward in the ledger

| Source | Added | What it is | Status |
| --- | --- | --- | --- |
| `council` | 2026-11-30 | 5 LLM personas read ranked yfinance headlines, vote, debate 1 round, vote again; prob = mean of 5 final votes. 5 tickers. | collecting |
| `quant` | 2026-11-27 | Each day picks 1 of 3 price strategies (`trend_atr_vol`, `regime_adaptive_v5`, `cross_sectional_mom`) by in-sample score; weight `w` -> `0.5 + 0.25(2w-1)`. 30 tickers. The daily pick is itself a 3-way selection, so count it as 3 tries. | collecting |
| `combined` | 2026-11-30 | 50/50 average of council and quant. | collecting |
| `random` | 2026-11-27 | Baseline: uniform in [0.25, 0.75], seeded by ticker + date. | collecting |
| `always_up` | 2026-11-27 | Baseline: fixed 0.55. | collecting |
| `reversal` | 2026-12-01 | Candidate 3, price only. Fade the as_of move vs SPY: `z` = that day's return minus SPY's, over its 60-session stdev; prob = `0.5 - 0.125 * clip(z, -2, 2)`. 30 tickers. | collecting. v2 backtest on 70 names (2026-12-13): rank IC +0.016 [0.008, 0.024], top-minus-bottom fifth +0.22%/5d, but the 2022-on IC interval touches 0 [-0.001, 0.022] and Brier skill is -0.05 (needs calibration): closest to an edge, not proven. Review rerun (2026-12-13b): rank IC passes Holm over 32 tests (p 0.016), but long-only top fifth net of 0.3%/side is -0.51% per 5 days vs the universe [-0.58%, -0.44%]: real but too small to trade for a Thai retail account |
| `news_split` | 2026-12-01 | Candidate 1. Same as `reversal` unless a headline was published since ~the previous close (20:00 UTC prior session); then follow the move: `0.5 + 0.125 * clip(z, -2, 2)`. Recorded only on live runs (news is not historical). 30 tickers. | collecting |
| `quant_5d` | 2026-12-13 | v2. Pooled L2 logistic on ~25 price features (groups A-D), 5-day target, refit with a 5-session purge. Also drives trade plans (triple barrier). 70 tickers (30 large + 40 mid). Rules: docs/v2-design.md. | collecting. Backtest 2017-2026 (docs/backtests/2026-12-13-v2-walk-forward.md): no edge. Brier skill vs always_up -0.004 [-0.010, 0.001], rank IC -0.003 [-0.019, 0.014]; its best days are market timing, not stock picking; trades 0.036R vs 0.031R for random names with the same exits. Review rerun on refreshed data (2026-12-13b): same verdict; Holm p = 1.0 on both tests; book CAGR 4.3% vs 4.4% for random names (the random control moved 2.8% -> 4.4% between runs, so one control run is noisy); long-only top fifth net -0.66% per 5 days |
| `follow_spy` | 2026-12-13 | v2 baseline: the same SPY-timing prob for every ticker (0.55 +/- 0.10 by SPY's 5-day z). | collecting. Backtest: Brier skill -0.014 [-0.019, -0.009] (worse than always_up) |
| `earnings_drift` | 2026-12-13 | v2, post-earnings focus: follow the earnings-reaction move vs SPY, one signal per report. | collecting. Backtest (2,563 reports): Brier skill -0.16 (probs too extreme; calibration should fix this), pooled rank corr +0.035, mean excess -0.24% [-0.53%, 0.04%]: no edge |
| `news_event` | 2026-12-13 | v2 News Event Scorer: 1 LLM call extracts events per headline, fixed formula scores them; post-earnings names first; abstains without material news. Max 30 calls/day. | collecting (forward only) |
| `combined_v2` | 2026-12-13 | v2 log-odds combiner of quant_5d, news_event, council, earnings_drift; Platt calibration after 300 scored; monthly skill weights; each <= 70%. | collecting (forward only) |
| `spy_vol_target` | 2026-12-13 (review) | Research, backtest only (not recorded daily). Hold SPY at exposure min(1, 15% / 20-day realized vol), using closes to t-1, traded at the close of t, changed only when it moves > 0.10; cash at 0%; 0.3%/side on every change. Compared with SPY buy-and-hold on CAGR, max drawdown, Sharpe. Rules: docs/v2-design.md s.9. | backtested 2026-12-13: Sharpe above SPY in all three periods (2000-on 0.55 vs 0.49, 2017-on 0.87 vs 0.81, 2022-on 0.62 vs 0.61), so it meets its pre-registered bar, but only just after 2022. Lower CAGR (6.6% vs 7.9% since 2000), max drawdown -44% vs -55%. A risk-control result, not a return edge |
| `spy_sma200` | 2026-12-13 (review) | Research, backtest only. Hold SPY when close(t-1) > SMA200(t-1), else cash at 0%; same timing and cost as `spy_vol_target`. | backtested 2026-12-13: fails. Sharpe 0.42 vs 0.49 (2000-on), 0.67 vs 0.81 (2017-on), 0.22 vs 0.61 (2022-on); cuts drawdown (-28% vs -55% since 2000) but whipsaws |
| `quant_5d_hold60` | 2026-12-13 (review) | Research, backtest only. The quant_5d book with the 10-session time stop replaced by 60 sessions; every other plan rule unchanged. Tests whether the 10-session exit is what loses to SPY. Compared with the same random-name control at 60 sessions. | backtested 2026-12-13 (docs/backtests/2026-12-13b-v2-review.md): average hold only rose 6.0 -> 7.4 sessions (stops and targets end most trades first). Book CAGR 5.6% vs 7.1% for random names and 10.4% for SPY at the same exposure: no edge; the exits, not the signal, drive the result |

## v3 core rules (added 2026-12-21, before their first run)

Slow, low-cost allocation rules, recorded forward in `data/core.db`. Rules, benchmarks and verdict
bars: docs/v3-core-design.md. The owner lifted the source freeze on 2026-12-21. Results are filled in
after the run; the rules do not change. Full report: docs/backtests/2026-12-21-v3-core.md.

| Rule | What it is | Status |
| --- | --- | --- |
| `core_vol` | SPY scaled to 15% volatility, T-bills on the rest | collecting. Backtested 2026-12-21: not proven. 8.9% vs 10.6% a year, worst drop -43% vs -55% |
| `core_trend` | SPY at the share of 3/6/9/12-month trends that are up | collecting. Backtested 2026-12-21: not proven. 8.9% vs 10.6%, -28% vs -55% |
| `core_gtaa` | 5 asset classes, each held above its 10-month average | collecting. Backtested 2026-12-21: not proven. 4.0% vs 10.6%, -15% vs -55% |
| `core_dual` | SPY or EFA by 12-month return, bonds when SPY trails T-bills | collecting. Backtested 2026-12-21: not proven. 8.5% vs 11.0%, -34% vs -55% |
| `sector_mom` | Top 3 of 9 sector ETFs by 12-1 month return, with a buffer | collecting. Backtested 2026-12-21: not proven. 7.7% vs 8.1%, -30% vs -55% |
| `stock_mom` | Top 10 of the 70 stocks by 12-1 month return, with a buffer | collecting. Backtested 2026-12-21: not proven. 28.3% vs 24.2% (70-stock average), -44% vs -37%; lower Sharpe (0.94 vs 1.02), 30 of 100 random portfolios did as well, survivorship-biased |
| `stock_multi` | As `stock_mom`, ranked on momentum, low vol, 52-week high, 1-month reversal | collecting. Backtested 2026-12-21: not proven. 15.1% vs 24.2%, -28% vs -37% |
| `core_blend` | Thirds of `core_vol`, `sector_mom`, `core_gtaa`: the main paper portfolio | collecting. Backtested 2026-12-21: not proven. 7.3% vs 10.6%, -21% vs -55%, same Sharpe (0.53) |

## Backtested only (legacy projects, before this repo)

| Idea | Where | Result |
| --- | --- | --- |
| `buy_hold`, `trend_atr_vol`, `regime_adaptive_v5`, `cross_sectional_mom` with walk-forward selection, costs, slippage | mini-project-quant | in-sample only; no forward evidence |
| Council v1 (news + 7-day price change, Streamlit) | AI-stock-council-sim | 6 sessions, 0 forward-evaluated |

## Candidates (not yet recording)

Ordered by expected value for this project. Each needs its own row above before it starts.

1. **News vs no-news large moves** (recording as `news_split` since 2026-12-01). After a large move, follow through when there was news and fade it when there was none. Uses both halves of this project. Evidence: Chan (2003, monthly) finds drift after bad news and reversal after big moves with no public news; Boudoukh et al. find, at the daily level, that reversals happen on no-news days. Risk: yfinance's news history is thin, so "no news" can be wrong.
2. **Cheap LLM news score, wider universe.** One LLM call per ticker's headlines instead of the 4-stage debate, run on more and smaller names with a liquidity filter. Evidence: Lopez-Lira & Tang find stronger predictability in small caps and after bad news, but the effect shrinks as LLM use spreads, and small caps cost more to trade. Also answers whether the 5-persona council adds anything over one call.
3. **Short-term reversal (price only)** (recording as `reversal` since 2026-12-01). The control for idea 1: if splitting by news does not beat plain reversal, idea 1 adds nothing.

## Bug fixes (not rule changes)

- **2026-12-13, short-side excess return.** `excess_return` compared DOWN signals with long SPY, so when SPY fell a short got SPY's fall credited twice. Now a DOWN signal is compared with short SPY. Old values are kept in `outcomes.excess_return_v1`; existing DOWN rows were re-scored once. On the collected ledger: quant DOWN mean excess +5.8% -> +1.7%, reversal +6.5% -> +1.7%. The same fix applies to the v2 backtest's mean excess column; the 2026-12-13 report keeps the old numbers and says so.

- **2026-12-13, reproducibility (reporting, not a rule change).** The two 2026-12-13 backtest runs gave different numbers (quant book CAGR 3.7% then 4.3%; control 2.8% then 4.4%) because each run downloaded fresh yfinance data (adjusted prices and earnings dates get revised) and the random control used one seed. From now on each run saves and hashes its data, and the control is run with 20 seeds and reported as a range (docs/v2-design.md s.10). No source is added, so the source count stays 16.

- **2026-12-21, paper portfolio page.** The page added up every closed `quant_5d` plan at 10% each, although only plans marked `selected` belong to the 10-position book. It showed about +13.9% (SPY +12.3%); counting only the 2 picked plans at their planned size gives +0.49% (SPY +0.24%). Display only: no stored row changed.
- **2026-12-21, missing names.** On 17 December 13 of 70 names got no `quant_5d` row, and two later runs stopped on a missing SPY bar. Downloads now retry failed or late bars, and the run reports the names it missed. The 17 December rows were not filled in afterwards.
- **2026-12-21, splits and dividends in trade scoring.** A plan's ATR is now rescaled when adjusted prices change after the plan was written. The rules are the same.

- **2026-12-23, scoring on incomplete price data.** Scoring counted rows, not exchange sessions, and used whatever bar Yahoo returned at run time. Two problems followed: (a) on 23 Dec Yahoo's history had no 22 Dec bar for any ticker, so the 5-session window for as_of 16 Dec would have ended on 24 Dec (6 sessions); (b) delayed crons on 15 Dec (15:41-17:03 UTC, market open) scored as_of 8 Dec on the unfinished 15 Dec bar (160 outcomes; SPY stored -3.97% vs -4.94% at the close). Fix (`trading_sim.sessions`, NYSE calendar via exchange_calendars): a bar counts only after its session's close + 15 min (early closes such as 24 Dec 13:00 New York included), and a signal or trade is scored only when every session from as_of to the exit is in the data; otherwise it waits. Rules (next open -> close at as_of+5 sessions) are unchanged. Outcomes already stored are not changed by this fix. **2026-12-24 (owner approved):** outcomes scored before their exit session's bar was final are moved to `outcomes_superseded` (whole old row kept as JSON) and scored again on the final bar by the next daily run (`daily.rescore_unfinished`). In the collected ledger that is exactly the 160 outcomes for as_of 2026-12-08 (scored 15 Dec 15:42 UTC); nothing else matches.

## Multiple testing

*Update 2026-12-21:* v3 adds 8 rules with one test each, so the v3 report uses Holm over 40 tests. The text below is the count before v3.

16 sources have been tried so far (baselines not counted; `quant` counts 3 because it picks 1 of 3 strategies daily; legacy `buy_hold` and council v1 count 1 each). With two tests per source (rank IC > 0, Brier better than always_up) that is 32 tests. The backtest report applies Holm's correction over 32 tests; a source "passes" only if its Holm-adjusted p is below 0.05. `news_event` also has ~13 hand-set constants (7 half-lives, the 1.5 / 1.25 / 0.5 / 0.3 multipliers, tier weights, scale) that cannot be backtested. They are frozen as researcher choices (docs/v2-design.md s.3) and are another reason to demand more of it than of a one-parameter rule.

## Ruled out for now, and why

- **New indicators or ML on the same 30 large caps:** high overfitting risk, little room left.
- **More personas or debate rounds:** more cost; personas from one model tend to think alike, so votes do not become more diverse.
- **PEAD (drift after earnings) on large caps:** Martineau finds it fading outside microcaps from 2001 and gone by 2006.
  It was still tried in v2 as `earnings_drift` because v2 added 40 mid caps, where the literature finds the drift lasted longer, and the owner asked for a post-earnings focus. The backtest found no edge there either (large or mid).
- **Leverage or options:** not before an edge is shown.

## Cost reality check

Turning the whole book over every 5 days is ~50 round trips a year. At the 0.1% the scorer
charges that is ~5% a year; at a realistic 0.3% (commission plus FX for a Thai account) ~15%.
A 55% hit-rate on a stock that moves ~2.5% per window earns roughly 0.25% gross per trade,
about the same as the cost. Ways to cut it: trade only the strongest signals, do not flip on
small changes, split capital into 5 tranches and rotate one a day, and put real commission,
FX and tax into the model before any paper or live trading.

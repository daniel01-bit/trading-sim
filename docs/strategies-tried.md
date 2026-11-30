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
| `reversal` | 2026-12-01 | Candidate 3, price only. Fade the as_of move vs SPY: `z` = that day's return minus SPY's, over its 60-session stdev; prob = `0.5 - 0.125 * clip(z, -2, 2)`. 30 tickers. | collecting |
| `news_split` | 2026-12-01 | Candidate 1. Same as `reversal` unless a headline was published since ~the previous close (20:00 UTC prior session); then follow the move: `0.5 + 0.125 * clip(z, -2, 2)`. Recorded only on live runs (news is not historical). 30 tickers. | collecting |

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

## Ruled out for now, and why

- **New indicators or ML on the same 30 large caps:** high overfitting risk, little room left.
- **More personas or debate rounds:** more cost; personas from one model tend to think alike, so votes do not become more diverse.
- **PEAD (drift after earnings) on large caps:** Martineau finds it fading outside microcaps from 2001 and gone by 2006.
- **Leverage or options:** not before an edge is shown.

## Cost reality check

Turning the whole book over every 5 days is ~50 round trips a year. At the 0.1% the scorer
charges that is ~5% a year; at a realistic 0.3% (commission plus FX for a Thai account) ~15%.
A 55% hit-rate on a stock that moves ~2.5% per window earns roughly 0.25% gross per trade,
about the same as the cost. Ways to cut it: trade only the strongest signals, do not flip on
small changes, split capital into 5 tranches and rotate one a day, and put real commission,
FX and tax into the model before any paper or live trading.

# v2 design and pre-registration

Approved by the owner on 2026-12-13 (Roadmap thread, `roadmap/roadmap-summary.md`). Written and
committed **before** the first backtest run and before any v2 signal was recorded. Every number
below is fixed; changing one after seeing a result makes that result in-sample. A change needs a
new source name and a new row in `docs/strategies-tried.md`.

Goal: profit from holding ~5 days to 3 months. **Known limit:** the planner below exits every trade by session 10, so v2 as built only tests the short end of that range; `quant_5d_hold60` (s.9) is the first test of longer holds. The system answers three questions per stock:
**buy or not, how high it may go, when to sell.** The original sources (quant, council, combined,
reversal, news_split, random, always_up) keep recording untouched until the 3-month review
(~8 Mar 2027). Everything here is added beside them, in `src/trading_sim/v2/` and in a separate
workflow step (`scripts/daily_v2.py`).

## 1. Universe

- `LARGE_30`: the original 30 large caps.
- `MID_40`: 40 mid caps chosen 2026-12-13 across sectors (`v2/universe.py`). Liquidity filter at
  signal time: median 20-day dollar volume >= $20M.
- Each ticker has a sector ETF (XLK, XLF, ...) for the sector feature and the sector cap.

## 2. Features (`v2/features.py`), all causal

| Group | Features |
| --- | --- |
| A regime | log(close/SMA50), log(close/SMA200), sign(SMA50-SMA200), log(EMA50/EMA150) (~weekly EMA10/30), ADX14, DI+ - DI-, 3- and 6-month return vs SPY |
| B entry | 1- and 5-day return z-scores, RSI2, RSI14, Bollinger z, distance to SMA20 in ATR, log volume / 20-day median, opening gap in ATR, MACD histogram change |
| C target/stop | ATR14 % of price, 20-day vol, distance to 52-week high |
| D risk | 120-day beta, VIX z-score (252 days), sector ETF vs its SMA50, SPY vs SMA200, SPY 5-day z |

Each is scaled to a unit-free number and clipped to [-5, 5]. Days to earnings is used by the
planner, not the model (history is too patchy).

## 3. Sources

| Source | Rule |
| --- | --- |
| `quant_5d` | Pooled L2 logistic regression (penalty 1.0 on standardized features), target = open(t+1) -> close(t+5) > 0. Trained on all tickers' rows whose label closed by as_of (5-session purge), rolling 8 years, min 2,000 rows. Live: refit every run. Backtest: refit at the first session of each month. Prob clipped to [0.05, 0.95]. |
| `follow_spy` | Baseline. Same prob for every ticker: 0.55 + 0.10 * clip(z, -2, 2) / 2, z = SPY 5-day return / (60-day daily stdev * sqrt 5). A source that cannot beat it was only timing the market. |
| `earnings_drift` | Post-earnings focus. Reaction window: before 09:30 NY = that session; at/after 16:00 = next session; unknown time = announcement day + next. z = window return vs SPY / (60-session stdev of the daily difference * sqrt(window)). One signal at the window's close: 0.5 + 0.125 * clip(z, -2, 2). |
| `news_event` | **Constants frozen 2026-12-13 as researcher choices; none can be backtested (no historical news), so none may be tuned on forward data either.** One LLM call per ticker extracts per headline: type, direction, severity 0-3 (rubric in `v2/news_event.py`), new/repeat, surprise. Score = direction x severity x tier (1.0/0.7/0.3) x novelty (1/0.3) x surprise (1.5/1) x 0.5^(age/half-life) x post-earnings (1.5 for earnings/guidance items within 10 sessions after a report) x priced-in (0.5 if same-sign move with abs z >= 2 on the news session; 1.25 if severity >= 2 and abs z < 0.5). prob = 0.5 + 0.25 tanh(S/4). Half-lives (days): earnings/guidance 20, rating 3, M&A 1, legal 10, management/product/contract 5, other 3, macro 0. Abstains (prob 0.5, `meta.abstain`) without a severity >= 2 item. `veto`: >= 2 negative severity >= 2 tier-1 items not priced in. `exit`: any negative severity 3. Same news cutoff as the council (before the next 09:30 NY open). Tickers: post-earnings names first (any cap), then the large caps, max 30 calls a day (`NEWS_EVENT_MAX_CALLS`). |
| `combined_v2` | Section 6. |

## 4. Scoring

All v2 sources get the ledger's existing scoring (next open -> close t+5, Brier, hit, vs SPY,
0.1% cost). New on top:

- **Cross-section**: rank IC (Spearman of prob vs 5-day return across tickers, per date) and the
  top-fifth minus bottom-fifth, and top-fifth minus all, 5-day return.
- **Trades** (triple barrier, `v2/trades.py`): entry next open; stop / target from the plan; if
  both touched the same day the stop counts; a gap through a level fills at the open; stop moves
  to break-even after +1.5 ATR; time stop at the close of session 10; flip exit at the next open
  after a quant_5d prob < 0.45. Round-trip cost 0.2%. Reported: expectancy in R, mean return,
  win rate, average hold, exit mix, equity curve, CAGR, max drawdown, Sharpe, vs SPY buy-and-hold
  and vs SPY scaled to the same average exposure.
- **Control for trades**: random names from the same eligible set (above SMA200, liquid, no
  earnings within 14 days), same count per day, same exits (no flip). If quant_5d trades do not
  beat this, the exits, not the signal, explain the result.
- Intervals: 95% circular block bootstrap over dates (10-session blocks in the backtest, 5 in the
  forward scoreboard).

## 5. Trade planner + risk guard (`v2/planner.py`)

- Buy only if prob_up >= 0.55, close > SMA200, liquid, no earnings within 14 calendar days, no
  news veto. Long only.
- Target range: P50 and P75 of the ticker's own 10-session MFE (from the next open, in ATR) over
  the last 500 sessions, using only past windows on the same side of SMA200; the barrier is P50
  clipped to [1, 4] ATR. Stop: P75 of MAE clipped to [1, 3] ATR. Fallback 2 / 3 / 1.5 ATR with
  < 30 windows.
- Size: min(10%, 0.5% risk / stop distance, 1% / worst 1st-percentile overnight gap); halved when
  VIX > 35. Portfolio: max 10 positions, 30% per sector, highest prob first.
- Exits: target, stop, break-even after +1.5 ATR, 10 sessions, prob flip < 0.45, and a
  negative severity-3 headline (`news_exit` flag; live only).
- Daily, buy plans are ranked by prob and `meta.plan.selected` marks the ones that fit the
  10-position, 30%-per-sector book (counting earlier picks still open). Every buy plan, picked or
  not, gets a simulated trade result.
- The plan is stored in the quant_5d signal's `meta.plan`; finished trades in the ledger table
  `trade_results`.

## 6. Calibration + combiner (`v2/combine.py`)

- Platt scaling per source on its scored signals before the month's first day, once it has >= 300
  scored (else identity).
- Monthly weights proportional to max(0, Brier skill vs always_up) over the last 180 days (>= 300
  scored); equal weights until then.
- Inputs: quant_5d, news_event (unless abstaining), council, earnings_drift. Weighted average of
  log-odds, each weight capped at 0.70; leftover weight goes to a 0.5 prior, so a lone source is
  shrunk to 70% of its log-odds.

## 7. Backtest (`v2/backtest.py`, `scripts/backtest_v2.py`)

- yfinance adjusted daily data from 2014-01-01; tests from 2017-01 to the latest complete label.
  Reported for all / large / mid and for 2017-2021 and 2022-on.
- Sources: quant_5d, earnings_drift (where yfinance has dates), reversal, follow_spy,
  always_up, random. news_event, council and combined_v2 cannot be backtested (no historical
  news) and are judged on forward data only.
- Verdict rule: a source "shows an edge" only if the whole 95% interval of its Brier skill vs
  always_up is above 0 **and** its rank IC interval is above 0 in **both** periods. For trades: the
  expectancy interval must clear the random-name control. Anything else is "no evidence yet".
- Known bias: survivorship (today's names), which flatters long-only results, mid caps most.

## 8. Extra data collected daily (`data/aux.db`)

earnings dates (with estimate / actual / surprise), VIX and sector ETF closes, one options
snapshot per ticker (expiry nearest 30 days: ATM call/put IV, put/call volume and open interest),
and every headline seen with publisher and tier. These cannot be backfilled later; they feed the
event study (real news half-lives) and the IV early-warning idea.

## 9. Added after review, 2026-12-13 (before running them)

Nothing in sections 1-8 changes. Added:

- **Bug fix:** a DOWN signal's excess return is now measured against short SPY (`scoring._excess`);
  see docs/strategies-tried.md "Bug fixes".
- **Multiple testing:** the backtest report gives one-sided block-bootstrap p-values for rank IC > 0
  and for Brier better than always_up, Holm-adjusted over 16 sources x 2 tests = 32.
- **Net long-only check:** for quant_5d and reversal, long the top fifth by prob for 5 days each
  date, minus a 0.6% round trip (0.3% per side, Thai retail incl. FX), against the equal-weight
  universe and against SPY.
- **New research rules, backtest only** (not recorded daily, so the forward source count stays
  frozen until the ~8 Mar 2027 review):
  - `spy_vol_target`: SPY exposure min(1, 0.15 / 20-day realized vol), vol from closes to t-1,
    traded at the close of t, changed only when the target moves > 0.10. No leverage.
  - `spy_sma200`: SPY when close(t-1) > SMA200(t-1), else cash.
  - Both: cash earns 0%, 0.3% per side on every change in exposure; compared with SPY
    buy-and-hold (one 0.3% entry) on CAGR, max drawdown, vol, Sharpe, for 2000-on (SPY history
    from 1993), 2017-on and 2022-on. Verdict: "better" only if Sharpe is higher in all three
    periods; CAGR and drawdown are reported, not judged (lower exposure trades one for the other).
  - `quant_5d_hold60`: the section 5 book with max hold 60 sessions instead of 10; everything
    else unchanged; compared with the random-name control at 60 sessions and with SPY at the
    same exposure.

## 10. Added after the second review, 2026-12-13 (before running them)

Reporting changes only. No rule in sections 1-9 changes and no past result is edited.

- **Random control, 20 seeds.** The random-name control (same eligible set and count each day,
  random order, same exits, no flip exits) was run with one seed (7). It is now run with seeds
  1-20, for the 10-session book and for `quant_5d_hold60`. The report gives, per metric (CAGR,
  Sharpe, max drawdown, expectancy R, mean return, trades): quant's value, the controls' median,
  10th-90th percentile, min-max, and how many of the 20 seeds did at least as well as quant.
  Read: quant "beats random picking" on a metric only if at most 1 of 20 seeds reaches it
  (about p < 0.1, one-sided); otherwise any gap is within what luck gives. Seed 7 is in the set,
  so the old single control is one of the 20.
- **Dataset hash and snapshot.** Each run saves its input data (`data_snapshot/prices.csv.gz`,
  `earnings.csv.gz`; prices rounded to 6 decimals, volume integer) and always runs from that
  saved copy. The report header prints the sha256 of the canonical data (per-series hashes in
  `data_manifest.json`, with last date and yfinance version). `--data <run>/data_snapshot` (or
  the `snapshot_run` input of the backtest workflow) reruns on the same data and gives the same
  numbers; `--end YYYY-MM-DD` cuts the data at a date. A fresh download changes the hash when
  Yahoo revises adjusted prices or earnings dates, which is why the two 2026-12-13 runs differ.

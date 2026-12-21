# trading-sim

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://daniel01-bit-trading-sim-appmain-v7x8dh.streamlit.app/)

**Language:** **English** | [ภาษาไทย](README.th.md)

trading-sim merges two earlier experiments into one project with one question:

> Do news signals (an LLM investor council), price signals (rule-based quant strategies), or the two combined, forecast 5-day returns better than holding SPY?

**Short answer today (21 Dec 2026): no edge proven so far. Holding SPY made more money than every ETF plan tested here.** Eight slower, low-cost rules (v3, 1993-2026) mostly had smaller worst losses, but none proved better than its benchmark after costs ([report](docs/backtests/2026-12-21-v3-core.md)). A 10-year walk-forward backtest of the v2 price sources (70 stocks, 2017-2026, rules fixed before the run) found no source that beats simple baselines after costs. The news sources cannot be backtested and have only 1-2 weeks of forward data. Full results: [docs/results-writeup.md](docs/results-writeup.md).

---

## Current Status (read first)

| Area | Status |
| :--- | :--- |
| Stage | Collecting forward data until the 3-month review (~8 Mar 2027). The original and v2 sources keep their rules; the owner lifted the source freeze on 21 Dec, and v3 records separately in `data/core.db` |
| Forward data (to 11 Dec) | 11 trading days, 1,604 signals on `collected-data`: quant 330, random 330, always_up 330, reversal 300, news_split 240, council 37, combined 37. The v2 sources (below) start recording from the 14 Dec run |
| Scored | 804 signals from 6 dates (27 Nov - 4 Dec). Far too few for any verdict: the intervals are wide and 30 stocks on one day are close to one bet |
| v2 backtest verdict | **No edge** for `quant_5d`, `earnings_drift`, `follow_spy`. `reversal` has a real cross-sectional signal (rank IC +0.016, passes Holm over 32 tests) but is **not** profitable long-only after a realistic 0.3% per side cost (-0.51% per 5 days vs the universe). The 10-stock trade book made 3.6% a year vs 10.2% for SPY at the same exposure, in the middle of 20 random-name controls (1.6% to 8.6%). Reports: [first run](docs/backtests/2026-12-13-v2-walk-forward.md), [review rerun](docs/backtests/2026-12-13b-v2-review.md), [20-seed control, hashed data](docs/backtests/2026-12-13c-v2-20-seed-control.md) |
| v3 backtest verdict | **0 of 8 rules proven** (Holm over 40 tests). The main portfolio `core_blend` made 7.3% a year vs 10.6% for SPY since Dec 2006, same Sharpe (0.53), worst drop -21% vs -55%. `stock_mom` made 28.3% vs 24.2% for its 70-stock average, but with more risk, on a list of today's winners, and 30 of 100 random portfolios did as well on Sharpe. [Report](docs/backtests/2026-12-21-v3-core.md) |
| Only v2-era rule that met its bar | `spy_vol_target` (hold SPY, scale to 15% vol): higher Sharpe than SPY in all three periods, but only just after 2022, and lower CAGR. A risk-control result, not a return edge. `spy_sma200` failed |
| Bug fixed 13 Dec | Excess return for DOWN signals was measured against long SPY, double-counting a falling market (quant DOWN +5.8% -> +1.7%). Now vs short SPY; old values kept in `excess_return_v1`. See [docs/strategies-tried.md](docs/strategies-tried.md) |
| Tests | ~228 `pytest` tests (CI: Ubuntu 3.11/3.12, Windows 3.12). LLM calls are mocked |
| Authorship | Code written primarily by AI coding assistants (Claude, with later bugfixes/audits by Antigravity). The author set the goals, the success criteria, the design direction, and reviewed the work |
| Live demo | Streamlit Community Cloud (badge above). Viewing needs no API key |

### v3 core (21 Dec 2026)

The v2 trades were held for days, and cost ate most of any gain. v3 asks whether holding for months does better. Eight rules, fixed in [docs/v3-core-design.md](docs/v3-core-design.md) before the first run:

- Four ETF timing rules (volatility scaling, trend, 5 asset classes, SPY or international), one sector momentum rule, two stock rules on the 70 names, and `core_blend`, the main paper portfolio (a third each of volatility scaling, sector momentum and 5 asset classes).
- 0.3% cost per side, T-bill interest on cash, trades one session after the decision.
- What the ETF rules are good for so far: smaller losses in bad markets, not more money.
- The daily run records each rule's holdings in `data/core.db` before the outcome is known, and never overwrites a recorded day.

### v2 (13 Dec 2026)

Added beside the original sources (which are unchanged), with every rule fixed in advance in [docs/v2-design.md](docs/v2-design.md):

- **`quant_5d`**: a pooled logistic model on ~25 price features, 5-day target, on 70 stocks (the 30 large caps + 40 mid caps), plus a **trade plan** per stock (buy or not, target range, stop, max 10-session hold, size, earnings and news vetoes) scored with a triple barrier.
- **`news_event`**: one LLM call per ticker extracts events from headlines; a fixed formula (frozen, ~13 hand-set constants) scores them, with a post-earnings focus.
- **`earnings_drift`**, **`follow_spy`** (a market-timing baseline), and **`combined_v2`** (calibrated log-odds combiner, each source capped at 70%).
- Extra daily data that cannot be backfilled later: earnings dates, VIX and sector ETFs, an options IV snapshot, every headline with its publisher.
- **Multiple testing:** 16 sources tried so far; the backtest applies Holm's correction over 32 tests.
- **Known limit:** the goal is holding 5 days to 3 months, but the planner exits by session 10. Allowing 60 sessions (`quant_5d_hold60`) barely changed holding time and did not help.

---

## How It Works

- **Council (news):** from [AI-stock-council-sim](https://github.com/daniel01-bit/AI-stock-council-sim). Headlines are ranked by source tier and recency, then five LLM personas vote, debate under limited information and vote again. Its probability is the mean of the five final `prob_up_5d` votes. It never sees technical indicators.
- **Quant (price):** from [mini-project-quant](https://github.com/daniel01-bit/mini-project-quant). Four strategies (`trend_atr_vol`, `regime_adaptive_v5`, `cross_sectional_mom`, `buy_hold`) with walk-forward selection, costs and slippage. The strategy with the best in-sample (first 70%) score is used; its latest position weight `w` maps to `prob_up = 0.5 + 0.25 * (2w - 1)`.
- **Combined:** a 50/50 average of the two, fixed before any results.
- **Baselines:** `random` (prob drawn uniformly from [0.25, 0.75], seeded by ticker and date) and `always_up` (fixed 0.55). A source only counts as having an edge if it also beats both.

- **Candidates** (logged in [docs/strategies-tried.md](docs/strategies-tried.md)), both reading the as_of day's move relative to SPY, in units of its 60-day volatility (`z`):
  - `reversal` (price only): bets the move reverses. `prob_up = 0.5 - 0.125 * clip(z, -2, 2)`.
  - `news_split`: the same, except when a headline came out since the previous close it bets the move continues: `0.5 + 0.125 * clip(z, -2, 2)`. The two differ only on news days, so comparing them shows whether telling news-driven moves from no-news moves helps. Recorded only on live runs, because past headlines are not available.

**Coverage:** the council runs on 5 names (`TICKERS`: NVDA, AAPL, MSFT, AMD, TSLA) because each session costs LLM calls; quant, the baselines and the two candidates run on a 30-stock liquid universe (`QUANT_TICKERS`, empty = default). Each council signal stores its token use in `meta["llm_usage"]`.

Every source emits the same `Signal` (ticker, date, source, `prob_up`, confidence, horizon). One SQLite ledger stores them. After 5 trading days each signal is scored from the next open (see Success Criteria) on Brier score, hit-rate and excess return vs SPY after a 0.1% cost.

```mermaid
flowchart LR
    NEWS["yfinance news"] --> C["Council: 5 LLM personas"]
    PRICE["yfinance prices"] --> Q["Quant: 4 strategies"]
    C --> COMB["Combined 50/50"]
    Q --> COMB
    C --> L[("Ledger (SQLite)")]
    Q --> L
    COMB --> L
    PRICE --> R["Reversal / news split"]
    NEWS --> R
    R --> L
    L --> E["Score: next open to T+5, vs SPY"]
    E --> L
    L --> D["Streamlit dashboard"]
```

The daily run is `.github/workflows/daily.yml` (weekdays from 21:37 UTC, 04:37 Bangkok time, after the US close, with fallback crons until 23:49 UTC and a backup dispatch at 21:52 UTC). A repeat run only fills gaps. Data lives on the `collected-data` branch.

**News cutoff.** The council and `news_split` read live headlines, so they run only while the news is still tradable: until **09:30 New York time on the next weekday after `as_of`** (the open that returns are scored from; DST handled by `zoneinfo`, so 14:30 UTC in winter and 13:30 UTC in summer). A run that starts later, for example a cron GitHub delayed into the next session, still records the price-only sources but skips these two and prints a warning. Exchange holidays are not modelled, which only makes the cutoff earlier. The check is `trading_sim.daily.news_is_current`.

## Success Criteria (fixed before any results)

Amended 1 Dec 2026, before any signal was scored (the first horizons close on 4 Dec). Nothing below may change once scoring starts.

- **Tradable returns only.** A signal is made after the close, so its return runs from the **next session's open** to the close 5 sessions after `as_of`. The close-to-close return is stored too, as a secondary number, because it credits after-hours moves (for example earnings released after 16:00 ET) that nobody could buy at the close.
- Brier score at least 0.01 below the 0.25 coin-flip baseline
- Better Brier score than both baselines (`random`, `always_up`) on the same tickers and dates
- Hit-rate above 55%, and mean excess return vs SPY above 0 after costs
- **Relative to SPY:** the same hit-rate and Brier are also reported for "did the stock beat SPY over the window" (`hit_vs_spy`, `brier_vs_spy`). Large stocks mostly move with the market over 5 days, so this is the measure of stock-picking skill.
- **Uncertainty:** every number is reported with a 95% block-bootstrap interval that resamples whole 5-day blocks of signal dates (`evaluation.scoreboard_ci`). Signals on the same day are not independent, so 30 tickers on one day count as far fewer than 30 bets. A criterion only counts as met when its whole interval clears the bar.
- Measured forward only. Progress reports at n ≥ 30 and n ≥ 60 scored signals per source; a verdict needs the interval test above, which is likely to take months, not weeks.
- **Every strategy tried is logged** in [docs/strategies-tried.md](docs/strategies-tried.md), losers included, so the number of attempts is known when judging the winners.

A source that misses these is reported as "no edge found".

---

## Dashboard

Ten pages. **Today**: one signal source at a time with a trust label (Proven / No edge found / Too early / On trial), the new version's trade plans, and a screener of every stock (signal, chance, target, stop, price, day %, one-month line, sector), with a side panel that draws entry, targets and stop on the chart. A one-line **Today** sentence says what the board asks you to do; the side panel adds a **before-you-buy checklist** and **money at risk** (what an amount you type makes or loses at the stop and targets). **Words used here** in the sidebar explains R, P50, edge and the rest. Star up to 5 **My stocks** (kept in the page link) and every page follows them; starred stocks alert when they reach target or stop. **Core portfolio** (what each v3 rule holds now, split over an amount you type, and its full test result against SPY), **Council** (run the AI council in the background on up to 5 stocks), **Quant** (how much of each stock the trend strategy holds), **Results** (one plain sentence per source, then scores with 95% ranges judged against the pre-registered rules, right-call rate over time, paper equity vs SPY, calibration and the trade journal), **Paper portfolio** (the new version's 10-stock paper book vs SPY), **History**, **Strategies on trial**, **How to use** and **API keys**. Data freshness, dark mode and language sit at the top right. Thai / English, light / dark, "trading desk" look: graphite panels, hairline rules, figures in IBM Plex Mono.

| Today | Results | Paper portfolio (dark, sample) |
|---|---|---|
| ![Today](docs/screenshots/dashboard_today.png) | ![Results](docs/screenshots/dashboard_results.png) | ![Paper portfolio](docs/screenshots/dashboard_portfolio_dark.png) |

![Core portfolio](docs/screenshots/dashboard_core_dark.png)

The core portfolio picture shows real backtest numbers. The other three use the built-in sample data, which is random by design, so the numbers in them mean nothing.

**Open it:**
- **Online:** the Streamlit badge at the top.
- **Windows:** double-click `run_dashboard.bat` (needs Python 3.11+; the first run sets up `.venv` in a few minutes).
- **macOS / Linux:** `./run_dashboard.sh`

The dashboard reads `TRADING_SIM_LEDGER`, else `data/ledger.db`, else downloads the ledger from the `collected-data` branch. With none of these it shows clearly labelled sample data. See [`app/README.md`](app/README.md).

---

## Limitations

- **Small and young forward sample.** Five council tickers, 30 (v2: 70) price tickers, two weeks of data. Months of daily runs are needed before any forward number is meaningful.
- **Survivorship bias in the backtest.** It uses today's names, which flatters long-only results, mid caps most.
- **No historical news.** yfinance only gives recent headlines, so the council cannot be backtested; it can only be measured forward.
- **LLM cost and quota.** With 1 debate round, the council makes **16 LLM calls per ticker per day** (1 researcher + 5 blind votes + 5 debate turns + 5 final votes; ~15k prompt / ~1.7k output tokens observed on 30 Nov) on the Gemini free tier, which limits how many tickers it can cover and caused 3 of 5 tickers to time out before pacing was added.
- **Simplified cost & calibration model.** Scoring charges a flat 0.1% round-trip cost and does not model short-borrow fees or FX (~0.3% realistic for a Thai retail account; see [docs/strategies-tried.md](docs/strategies-tried.md)). Also, `brier_vs_spy` evaluates `prob_up` (defined as P(return > 0)) against beating SPY directly, which is slightly conservative because SPY has positive drift.
- **Paper only.** Trades go to a local paper broker. Alpaca and Binance are not connected, by design, until an edge is shown.
- **Not investment advice.** This is a research project.

## Layout

```
src/trading_sim/
  signals/      Signal schema + pre-registered combiner (50/50)
  ledger/       SQLite store, read API for the dashboard
  evaluation/   scoring and per-source scoreboard
  council/      news signal: news ranking, 4-stage LLM council, meta-judges
  quant/        price signal: indicators, 4 strategies, walk-forward, universe scan
  strategies/   candidate strategies (reversal, news_split)
  v2/           v2 sources, trade planner, triple-barrier scoring, backtest (docs/v2-design.md)
  core/         v3 slow rules, engine, forward record (docs/v3-core-design.md)
  broker/       local paper broker + circuit breaker
  daily.py      the daily run (signals -> ledger -> scoring)
scripts/daily_run.py, daily_v2.py, daily_core.py, backtest_v2.py, backtest_core.py
scripts/check_store.py   stops the daily push if any history table lost rows
app/            Streamlit dashboard
```

## Development

```bash
pip install -e '.[dev,app]'
python -m pytest
```

Run one day locally (needs internet access to Yahoo Finance):

```bash
GEMINI_API_KEY=... python scripts/daily_run.py          # council + quant + combined
python scripts/daily_run.py --no-council                  # quant only
```

The scheduled run needs the repository secret `GEMINI_API_KEY`. Without it, only quant signals are recorded.

### Merging: wait for green CI

Merge a pull request only after all three CI checks (`test (ubuntu-latest, 3.11)`, `test (ubuntu-latest, 3.12)`, `test (windows-latest, 3.12)`) are green. Two hotfixes on 2026-12-13 (a Python 3.11 f-string, a stale Streamlit module) came from merging within minutes of opening. To make GitHub enforce it: Settings -> Branches -> Add branch protection rule for `main` -> "Require status checks to pass before merging" -> pick the three checks above -> also tick "Do not allow bypassing the above settings".

Backtests are reproducible: each run on the `backtest-results` branch has a `data_snapshot/` and a dataset sha256 in its report. Rerun with `python scripts/backtest_v2.py --data runs/<run>/data_snapshot`, or the backtest workflow's `snapshot_run` input.

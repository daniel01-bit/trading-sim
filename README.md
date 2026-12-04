# trading-sim

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://daniel01-bit-trading-sim-appmain-v7x8dh.streamlit.app/)

**Language:** **English** | [ภาษาไทย](README.th.md)

trading-sim merges two earlier experiments into one project with one question:

> Do news signals (an LLM investor council), price signals (rule-based quant strategies), or the two combined, forecast 5-day returns better than holding SPY?

**Short answer today: unknown.** The daily run started on 27 Nov 2026 and no signal has reached its 5-day horizon yet. This README will say "no edge found" if that is what the data shows.

---

## Current Status (read first)

| Area | Status |
| :--- | :--- |
| Stage | Step 3 of 4: the daily run is built and collecting data |
| Data so far | 2 trading days (27 Nov & 30 Nov 2026 on `collected-data`). Quant: 60 (30/day). Baselines: 60 `random`, 60 `always_up`. Candidates: 30 `reversal`, 30 `news_split` (30 Nov). Council: 2 (AAPL, MSFT on 30 Nov — 3 of 5 tickers missed the first run due to Gemini free-tier 429 retries hitting the 45-min workflow timeout; pacing added in `daily.yml`). Combined: 2 |
| Scored signals | **0.** The first 5-day horizons close around 4 Dec 2026. Results are reported only at n ≥ 30 scored signals per source, and again at n ≥ 60 |
| Predictive evidence | **None yet.** Earlier projects also had none: the council had 6 sessions and 0 forward-evaluated |
| Tests | 115 `pytest` tests, all pass (verified on Windows; CI runs Ubuntu 3.11/3.12 and Windows 3.12). LLM calls are mocked, so they check logic, not prediction quality |
| Size | ~12,000 lines of source Python (no source file over 500 lines) + ~2,400 lines of tests |
| Authorship | Code written primarily by AI coding assistants (Claude, with later bugfixes/audits by Antigravity). The author set the goals, the success criteria, the design direction, and reviewed the work |
| Live demo | Streamlit Community Cloud (badge above). Viewing needs no API key. To run the council there, put your own key in the sidebar and press **Run council** on the Council page; those runs are saved in History as previews and are not added to the ledger |

### What's new (1 Dec 2026)

- **Scoring now counts only tradable returns (total-return adjusted).** A signal is made after the close, so its return runs from the next session's open, not from the close it was made at, using `auto_adjust=True` (splits + dividends) for both the ticker and SPY. This stops the council getting credit for after-hours jumps (for example earnings released after 16:00 ET) that nobody could buy at the close, and avoids miscounting ex-dividend drops as losses. Close-to-close is still stored as a secondary number.
- **Scored against SPY as well.** Each outcome also records whether the stock beat SPY over the window (`hit_vs_spy`, `brier_vs_spy`), which measures stock-picking rather than riding the market.
- **Honest error bars.** Every metric now comes with a 95% block-bootstrap interval; a criterion only passes when the whole interval clears the bar.
- **Two new candidate strategies**, recorded daily on the 30-stock universe at no API cost: `reversal` and `news_split` (see How It Works below).
- **Every strategy tried is logged** in [docs/strategies-tried.md](docs/strategies-tried.md), with the ideas ruled out and a cost check.
- **Reliability & Windows fixes.** Fixed a POSIX-only date format (`%-d`) that crashed English-mode dashboard pages on Windows and added Windows to CI; split `run_daily` into price-sources-first + time-capped council (10 min/session, 40 min budget) so LLM rate limits never block price data; paced Gemini calls in `daily.yml` (2 concurrent, 4.5s interval, 60 min timeout + fallback crons at 22:15 & 23:45 UTC); hardened `run_daily` retries so missing baselines/candidates/`combined` backfill without re-running `quant`/`council`; deduplicated price indices in return scoring; made ledger downloads atomic.

These rules were changed before any signal was scored, and are frozen from 4 Dec, when the first signals reach their horizon.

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

Seven pages: **Today** (pick up to 5 **My stocks**, kept in the page link; every page then follows them; how strongly each stock points up or down, a BUY / HOLD / SELL / WAIT per ticker, price chart in 15m / 1h / 1D with signal markers), **Council** (pick up to 5 stocks with group and 7-day-mover helpers, run the council in the background, get a clear BUY / HOLD / SELL / WAIT; plus the scored daily council with each persona's vote, headlines and summary), **Quant** (how much of each stock the best price-only strategy holds, with strategy and market regime; stocks the daily run skips are computed on the spot), **Strategies on trial** (the research candidates `reversal` / `news_split`: each day's move vs SPY in z, headline count and both probabilities, no BUY / SELL), **History** (every council run with its action, and the Scores tab: each metric with its 95% block-bootstrap range, the SPY-relative Brier and hit-rate, pass/fail per criterion judged on the whole range, and the research candidates `reversal` / `news_split` in their own list) **How to use** (a user guide) and **API keys** (setup guide). The API key goes in the sidebar and stays in your browser session. Dark mode and language toggles are pinned at the top. Thai / English, light / dark.

| Today | Council | Scoreboard (dark) |
| :---: | :---: | :---: |
| ![Today](docs/screenshots/dashboard_today.png) | ![Council](docs/screenshots/dashboard_council.png) | ![Scoreboard](docs/screenshots/dashboard_scoreboard_dark.png) |

The screenshots use the built-in sample data, which is random by design, so the numbers in them mean nothing.

**Open it:**
- **Online:** the Streamlit badge at the top.
- **Windows:** double-click `run_dashboard.bat` (needs Python 3.11+; the first run sets up `.venv` in a few minutes).
- **macOS / Linux:** `./run_dashboard.sh`

The dashboard reads `TRADING_SIM_LEDGER`, else `data/ledger.db`, else downloads the ledger from the `collected-data` branch. With none of these it shows clearly labelled sample data. See [`app/README.md`](app/README.md).

---

## Limitations

- **Small and young sample.** Five council tickers, 30 quant tickers, a few days of data. Weeks of daily runs are needed before any number is meaningful.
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
  broker/       local paper broker + circuit breaker
  daily.py      the daily run (signals -> ledger -> scoring)
scripts/daily_run.py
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

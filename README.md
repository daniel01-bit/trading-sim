# trading-sim

**Status: step 3 of 4 (daily run built, collecting). No forward results yet, and no evidence of predictive edge.**

trading-sim merges two earlier experiments into one project with one question:

> Do news signals (an LLM investor council), price signals (rule-based quant strategies), or the two combined, forecast 5-day returns better than holding SPY?

- **Council (news):** [AI-stock-council-sim](https://github.com/daniel01-bit/AI-stock-council-sim), where five LLM personas read ranked news, vote, debate and vote again.
- **Quant (price):** [mini-project-quant](https://github.com/daniel01-bit/mini-project-quant), which runs four strategies with walk-forward selection, costs and slippage.

Every source emits the same `Signal` (ticker, date, source, `prob_up`, confidence, horizon). One SQLite ledger stores them, and each is scored after its horizon on Brier score, hit-rate and excess return vs SPY after a 0.1% cost.

## Success criteria (fixed before any results)

- Brier score at least 0.01 below the 0.25 coin-flip baseline
- Hit-rate above 55%, and mean excess return vs SPY above 0 after costs
- Better Brier score than both baselines (`random`, `always_up`) on the same tickers and dates
- Measured forward only, reported at n ≥ 30 scored signals per source and again at n ≥ 60

If a source misses these, the report says "no edge found".

## Plan

1. **Scaffold:** package layout, `Signal`, ledger, scoring, CI.
2. **Port and refactor** both projects into `src/trading_sim/` (no file over 500 lines), carrying their tests.
3. **One daily run** (`.github/workflows/daily.yml`, 21:30 UTC on weekdays) writes council, quant and combined signals to the ledger and scores every signal whose horizon has passed. Data lives on the `collected-data` branch. A Streamlit dashboard reads the ledger.
4. **Report** results honestly once something worth reporting shows up.

## Layout

```
src/trading_sim/
  signals/      Signal schema + pre-registered combiner (50/50)
  ledger/       SQLite store, read API for the dashboard
  evaluation/   scoring and per-source scoreboard
  council/      news signal: news ranking, 4-stage LLM council, meta-judges
  quant/        price signal: indicators, 4 strategies, walk-forward, universe scan
  broker/       local paper broker + circuit breaker
  daily.py      the daily run (signals -> ledger -> scoring)
scripts/daily_run.py
app/            Streamlit dashboard
```

## Development

```bash
pip install -e '.[dev]'
python -m pytest
```

Run one day locally (needs internet access to Yahoo Finance):

```bash
GEMINI_API_KEY=... python scripts/daily_run.py          # council + quant + combined
python scripts/daily_run.py --no-council                  # quant only
```

How signals become probabilities (both fixed before any results):
- **Council:** the mean of the five final-vote `prob_up_5d` values.
- **Quant:** the strategy with the best in-sample (first 70%) score; its latest position weight `w` maps to `prob_up = 0.5 + 0.25 * (2w - 1)`.
- **Combined:** a 50/50 average of the two.
- **Baselines:** `random` (a prob drawn uniformly from [0.25, 0.75], seeded by ticker and date) and `always_up` (a fixed 0.55). A source only counts as having an edge if it also beats both.

Coverage: the council runs on 5 names (`TICKERS`), because each session costs LLM calls; quant and the baselines run on the 30-stock liquid universe (`QUANT_TICKERS`, empty = default). Each council signal stores its token use in `meta["llm_usage"]`.

The scheduled run needs the repository secret `GEMINI_API_KEY`. Without it, only quant signals are recorded.

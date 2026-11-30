# trading-sim

**Status: step 2 of 4 (port done, daily run next). No forward results yet, and no evidence of predictive edge.**

trading-sim merges two earlier experiments into one project with one question:

> Do news signals (an LLM investor council), price signals (rule-based quant strategies), or the two combined, forecast 5-day returns better than holding SPY?

- **Council (news):** [AI-stock-council-sim](https://github.com/daniel01-bit/AI-stock-council-sim), where five LLM personas read ranked news, vote, debate and vote again.
- **Quant (price):** [mini-project-quant](https://github.com/daniel01-bit/mini-project-quant), which runs four strategies with walk-forward selection, costs and slippage.

Every source emits the same `Signal` (ticker, date, source, `prob_up`, confidence, horizon). One SQLite ledger stores them, and each is scored after its horizon on Brier score, hit-rate and excess return vs SPY after a 0.1% cost.

## Success criteria (fixed before any results)

- Brier score at least 0.01 below the 0.25 coin-flip baseline
- Hit-rate above 55%, and mean excess return vs SPY above 0 after costs
- Measured forward only, reported at n ≥ 30 scored signals per source and again at n ≥ 60

If a source misses these, the report says "no edge found".

## Plan

0. **Collect now.** `.github/workflows/collect-legacy.yml` runs both legacy projects every US trading day and stores their output on the `collected-data` branch.
1. **Scaffold** (this step): package layout, `Signal`, ledger, scoring, CI.
2. **Port and refactor** both projects into `src/trading_sim/` (no file over 500 lines), carrying their tests.
3. **One daily run** writes council, quant and combined signals to the ledger, plus a Streamlit scoreboard.
4. **Report** results honestly.

## Layout

```
src/trading_sim/
  signals/      Signal schema + pre-registered combiner (50/50)
  ledger/       SQLite store, read API for the dashboard
  evaluation/   scoring and per-source scoreboard
  council/      news signal: news ranking, 4-stage LLM council, meta-judges
  quant/        price signal: indicators, 4 strategies, walk-forward, universe scan
  broker/       local paper broker + circuit breaker
scripts/legacy/ step 0 collector helpers
app/            Streamlit dashboard
```

## Development

```bash
pip install -e '.[dev]'
python -m pytest
```

The daily collector needs the repository secret `GEMINI_API_KEY`. Without it, only the quant side is collected.

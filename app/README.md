# trading-sim dashboard

Streamlit dashboard over the forward-evaluation ledger. Read-only: it never writes signals or runs the council.

```bash
pip install -e '.[app]'
streamlit run app/main.py
```

Ledger lookup: `$TRADING_SIM_LEDGER`, else `data/ledger.db` (same default as the daily runner), else
`data/ledger.db` downloaded hourly from the `collected-data` branch (`$TRADING_SIM_LEDGER_URL`, set it to
empty to disable). If none is found it shows a labelled sample ledger.

Pages: **Today** (latest signals per source, council/quant disagreement, price chart with signal markers),
**Council** (persona votes, Gate 5 headlines, debate summary), **Quant** (strategy, regime, per-strategy
probabilities, paper equity), **Scoreboard** (Brier, hit-rate, excess vs SPY per source against the
pre-registered criteria; "too early" below n = 30).

Layout: a dark hero panel (one big number + slim bar strip) above light rounded sheets of rows. Colors follow AI Stock Council Sim, in light and dark (follows the system setting; switch in ⋮ → Settings).
**API keys & brokers** page: step-by-step guide for Gemini / OpenAI / Anthropic / Ollama keys, preparing Alpaca / Binance
paper / testnet accounts (not connected yet, by plan), where to put them (.env, GitHub Actions secrets, Streamlit Cloud), and whether each is set
(never the value). Price charts use TradingView Lightweight Charts v4.2.1 (Apache-2.0),
vendored in `app/static/` so they work offline. Prices come from yfinance when installed, otherwise the
chart is skipped. Signal detail is read from each signal's `meta`; see `docs/signal-meta.md`.

Tests: `python -m pytest tests/app`.

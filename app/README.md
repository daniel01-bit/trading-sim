# trading-sim dashboard

Streamlit dashboard over the forward-evaluation ledger. Read-only: it never writes signals or runs the council.

```bash
pip install -e '.[app]'
TRADING_SIM_LEDGER=path/to/ledger.db streamlit run app/main.py   # real ledger
streamlit run app/main.py                                        # sample data (no ledger set)
```

Pages: **Today** (latest signals per source, council/quant disagreement, price chart with signal markers),
**Council** (persona votes, Gate 5 headlines, debate summary), **Quant** (strategy, regime, per-strategy
probabilities, paper equity), **Scoreboard** (Brier, hit-rate, excess vs SPY per source against the
pre-registered criteria; "too early" below n = 30).

Theme follows AI Stock Council Sim. Price charts use TradingView Lightweight Charts v4.2.1 (Apache-2.0),
vendored in `app/static/` so they work offline. Prices come from yfinance when installed, otherwise the
chart is skipped. Signal detail is read from each signal's `meta`; see `docs/signal-meta.md`.

Tests: `python -m pytest tests/app`.

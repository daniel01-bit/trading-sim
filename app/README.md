# trading-sim dashboard

Streamlit dashboard over the forward-evaluation ledger. Read-only: it never writes signals or runs the council.

**Windows:** double-click `run_dashboard.bat` in the repo folder (first run sets up `.venv`, needs Python 3.11+).
**macOS / Linux:** `./run_dashboard.sh`. Or by hand: `pip install -e '.[app]' && streamlit run app/main.py`.

**Streamlit Community Cloud:** [deploy](https://share.streamlit.io/deploy?repository=daniel01-bit/trading-sim&branch=main&mainModule=app/main.py)
with repository `daniel01-bit/trading-sim`, branch `main`, main file `app/main.py`, Python 3.12. It installs from
`requirements.txt` and reads the ledger from the `collected-data` branch, so it needs no secrets.

Ledger lookup: `$TRADING_SIM_LEDGER`, else `data/ledger.db` (same default as the daily runner), else
`data/ledger.db` downloaded hourly from the `collected-data` branch (`$TRADING_SIM_LEDGER_URL`, set it to
empty to disable). If none is found it shows a labelled sample ledger.

Pages: **Today** (latest signals per source, council/quant disagreement, price chart with signal markers),
**Council** (persona votes, Gate 5 headlines, debate summary), **Quant** (strategy, regime, per-strategy
probabilities, paper equity), **Scoreboard** (Brier, hit-rate, excess vs SPY per source against the
pre-registered criteria; "too early" below n = 30).

Layout: a dark hero panel (one big number + slim bar strip) above light rounded sheets of rows. Colors follow AI Stock Council Sim, in light and dark (follows the system setting; switch in ⋮ → Settings).
**Run council** page: type a Gemini / OpenAI / Anthropic key (session only, never saved) or an Ollama URL, pick up to 5 tickers and run the council now. Results are previews and are not written to the ledger. On a deployed app a server-side key is used only if `TRADING_SIM_ALLOW_SERVER_KEY=1`; on localhost the `.env` key is used when nothing is typed.

**API keys & brokers** page: step-by-step guide for Gemini / OpenAI / Anthropic / Ollama keys, preparing Alpaca / Binance
paper / testnet accounts (not connected yet, by plan), where to put them (.env, GitHub Actions secrets, Streamlit Cloud), and whether each is set
(never the value). Price charts use TradingView Lightweight Charts v4.2.1 (Apache-2.0),
vendored in `app/static/` so they work offline. Prices come from yfinance when installed, otherwise the
chart is skipped. Signal detail is read from each signal's `meta`; see `docs/signal-meta.md`.

Tests: `python -m pytest tests/app`.

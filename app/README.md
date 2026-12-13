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

Pages (sidebar groups Signals / Results / More): **Today** (latest signals per source, council/quant disagreement, price chart with signal markers, and the new version's **trade plan cards** from `quant_5d` `meta["plan"]`: buy or not, entry, target range, stop, max hold, exit rules, risk flags; `app/plan.py`),
**Council** (persona votes, Gate 5 headlines, debate summary), **Quant** (strategy, regime, per-strategy
probabilities), **Results** (`views/results.py`, tabs: **Scores** with Brier, hit-rate, excess vs SPY per
source against the pre-registered criteria (`app/verdict.py`), each with a 95% block-bootstrap range from `app/scores.py` (same numbers as `evaluation.scoreboard_ci`); a criterion is met only when the whole range clears the bar, and beating a baseline means the range of the matched-pair Brier gap is below 0; new-version sources (`quant_5d`, `combined_v2`) get their own sheet, research candidates (`reversal`, `news_split`, `earnings_drift`, `news_event`) are listed apart and never decide the verdict, `follow_spy` is shown with the baselines; "too early" below n = 30.
**Equity curve**: paper equity and drawdown vs SPY for a fixed rule (`app/perf.py`: each day the top 5 "up" signals, next open to close 5 sessions later, 1/5 of the money per day, 0.1% cost). **Calibration**: predicted vs actual up-rate per source. **Trade journal**: closed paper trades from `Ledger.list_trade_results()` when the ledger has them (R, exit reason, vs SPY)),
**History** (every council run with its action, 20 at a time), **Strategies on trial**, **How to use** (`views/guide.py`) and **API keys**.
Until the new version has real data, sample mode adds a labelled `quant_5d` sample with plans and trades (`app/sample.py: build_sample_v2`).

My stocks: picked on Today (max 5, kept as `?w=NVDA,AAPL`). `main.py` filters the shared signals and outcomes to them, so every page follows; Quant computes a live signal (`app/live_quant.py`, same `quant_signal` as the daily run, shown only, never written to the ledger) for picked stocks the daily run does not cover, and the Council run picker starts from them.

Layout: "jade and lacquer" palette (cool mineral page, deep slate ink; jade = buy/up, steel blue = hold, brass = wait, lacquer red = sell/down), Anuphan font, light and dark (follows the system setting until you flip the Dark toggle pinned at the top). Today opens on a decision board: how many stocks to buy / hold / wait / sell and which. Every page uses one vocabulary from `app/actions.py` (Buy / Hold / Wait / Sell, ซื้อ / ถือ / รอ / ขาย). The API key panel is on the Council page.

**Council** page runs the council: put a Gemini / OpenAI / Anthropic key (session only, never saved) or an Ollama URL in the sidebar, pick up to 5 tickers (group and 7-day-mover helpers), press Run. The run is a background thread (`app/runs.py`), so it keeps going when you switch pages; each ticker is saved to `data/dashboard_runs/` (`TRADING_SIM_RUNS_DIR`) and shown in **History** with a BUY / HOLD / SELL / WAIT (`council_run.recommend`). Results are previews and are not written to the ledger. On a deployed app a server-side key is used only if `TRADING_SIM_ALLOW_SERVER_KEY=1`; on localhost the `.env` key is used when nothing is typed.

**API keys & brokers** page: step-by-step guide for Gemini / OpenAI / Anthropic / Ollama keys, preparing Alpaca / Binance
paper / testnet accounts (not connected yet, by plan), where to put them (.env, GitHub Actions secrets, Streamlit Cloud), and whether each is set
(never the value). Price charts use TradingView Lightweight Charts v4.2.1 (Apache-2.0),
vendored in `app/static/` so they work offline. Prices come from yfinance when installed, otherwise the
chart is skipped. Signal detail is read from each signal's `meta`; see `docs/signal-meta.md`.

Tests: `python -m pytest tests/app`.

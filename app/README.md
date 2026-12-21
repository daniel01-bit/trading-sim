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

Pages (sidebar groups Signals / Results / More): **Today** (`views/today.py`: one source at a time on a board, each with a trust label from `app/status.py` (Proven / No edge found / Too early / On trial, judged by the same pre-registered rules as Results; v2 sources also note the backtest found no edge), the new version's **trade plan cards** from `quant_5d` `meta["plan"]` (`app/plan.py`), and a **screener**: themed HTML rows (not `st.dataframe`, whose canvas ignores the dark toggle), each covered by an invisible full-row button: name and sector, a short signal word, chance, target / stop for plans, price with day change, one-month line; signal pills with counts, a sort and a Filter popover (sector, size); tap a row for the side panel: candles with entry / P50 / P75 / stop lines, plan, reasons and every source's view. On a phone the panel scrolls into view. Starred stocks that reach their target or stop get an alert. Prices come from the collected-data price cache, `app/prices.py`),
**Core portfolio** (`views/core.py`, data in `app/core_data.py`: current holdings of each v3 rule from `data/core.db`, the saved backtest in `app/static/core_backtest.json` made by `scripts/export_core_summary.py`, and the forward result; the headline shows SPY's return beside the portfolio's), **Council** (persona votes, Gate 5 headlines, debate summary), **Quant** (strategy, regime, per-strategy
probabilities), **Results** (`views/results.py`, tabs: **Scores** with Brier, hit-rate, excess vs SPY per
source against the pre-registered criteria (`app/verdict.py`), each with a 95% block-bootstrap range from `app/scores.py` (same numbers as `evaluation.scoreboard_ci`); a criterion is met only when the whole range clears the bar, and beating a baseline means the range of the matched-pair Brier gap is below 0; new-version sources (`quant_5d`, `combined_v2`) get their own sheet, research candidates (`reversal`, `news_split`, `earnings_drift`, `news_event`) are listed apart and never decide the verdict, `follow_spy` is shown with the baselines; "too early" below n = 30.
**Equity curve**: paper equity and drawdown vs SPY for a fixed rule (`app/perf.py`: each day the top 5 "up" signals, next open to close 5 sessions later, 1/5 of the money per day, 0.1% cost). **Calibration**: predicted vs actual up-rate per source. **Trade journal**: closed paper trades from `Ledger.list_trade_results()` when the ledger has them (R, exit reason, vs SPY)),
**Paper portfolio** (`views/portfolio.py`: `quant_5d` plans marked `plan.selected` only, closed ones sized by `size_pct`; open positions, one per stock, against target and stop; closed trades' running profit vs SPY with the same money; an empty state until v2 data arrives), **History** (every council run with its action, 20 at a time), **Strategies on trial**, **How to use** (`views/guide.py`) and **API keys**.
Until the new version has real data, sample mode adds a labelled `quant_5d` sample with plans and trades (`app/sample.py: build_sample_v2`).

My stocks: picked on Today (max 5, kept as `?w=NVDA,AAPL`). `main.py` filters the shared signals and outcomes to them, so every page follows; Quant computes a live signal (`app/live_quant.py`, same `quant_signal` as the daily run, shown only, never written to the ledger) for picked stocks the daily run does not cover, and the Council run picker starts from them.

Layout: "jade and lacquer" palette (cool mineral page, deep slate ink; jade = buy/up, steel blue = hold, brass = wait, lacquer red = sell/down, grey = out of trend), Anuphan font, light and dark (follows the system setting until you flip the Dark toggle). Text colours pass WCAG AA (4.5:1) in both modes; green and red always come with an arrow. The top-right bar holds data freshness (green dot = up to date with the last daily run, brass = one trading day behind, red = older; dot only on phones), dark mode and language. Vocabulary from `app/actions.py` depends on the source: council and combined speak Buy / Hold / Wait / Sell, the old quant speaks trend (In trend / Partly / Out of trend, not a sell call), `quant_5d` speaks plan (Buy into book / Buy but book full / No buy). Results opens with one plain sentence per source ("right 62% of 180 signals · not better than guessing yet"); the numbers and rule checks fold underneath. The API key panel is on the Council page. Tables (open positions, closed trades, the Results trade journal, the key list on Setup) are plain HTML from `theme.html_table`, not `st.dataframe`, so they follow the Dark toggle; when the toggle differs from the system setting, `theme._base_override` also repaints menus that float outside the page (Filter popover, drop-downs, calendar, tooltips), switches and radio dots.

**Council** page runs the council: put a Gemini / OpenAI / Anthropic key (session only, never saved) or an Ollama URL in the sidebar, pick up to 5 tickers (group and 7-day-mover helpers), press Run. The run is a background thread (`app/runs.py`), so it keeps going when you switch pages; each ticker is saved to `data/dashboard_runs/` (`TRADING_SIM_RUNS_DIR`) and shown in **History** with a BUY / HOLD / SELL / WAIT (`council_run.recommend`). Results are previews and are not written to the ledger. On a deployed app a server-side key is used only if `TRADING_SIM_ALLOW_SERVER_KEY=1`; on localhost the `.env` key is used when nothing is typed.

**API keys & brokers** page: step-by-step guide for Gemini / OpenAI / Anthropic / Ollama keys, preparing Alpaca / Binance
paper / testnet accounts (not connected yet, by plan), where to put them (.env, GitHub Actions secrets, Streamlit Cloud), and whether each is set
(never the value). Price charts use TradingView Lightweight Charts v4.2.1 (Apache-2.0),
vendored in `app/static/` so they work offline. Prices come from yfinance when installed, otherwise the
chart is skipped. Signal detail is read from each signal's `meta`; see `docs/signal-meta.md`.

Tests: `python -m pytest tests/app`.

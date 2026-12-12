"""Version 2 of the backend (approved 2026-12-13): new sources that run *beside* the original
ones, never instead of them. See docs/v2-design.md for every rule and constant, fixed before
the first backtest or forward signal.

Modules:
    universe     large caps (the original 30) + 40 mid caps, and each ticker's sector ETF
    features     price features in four groups (A regime, B entry, C target/stop, D risk)
    quant5d      pooled logistic model on those features, 5-day horizon
    baselines    follow_spy (a pure market-timing baseline)
    earnings     earnings_drift: follow the earnings-reaction move
    news_event   News Event Scorer: 1 LLM call extracts events, a fixed formula scores them
    planner      trade plan per signal (entry / target range / stop / max hold / size) + risk guard
    trades       triple-barrier simulation, R multiples, equity curve, drawdown, rank IC
    combine      calibration + log-odds combiner, each source capped at 70%
    aux_store    SQLite store for extra data (earnings dates, VIX/sectors, options IV, news items)
    collect      network fetchers (yfinance) for the above
    journal      trade_plans / trade_outcomes tables in the ledger
    daily        the v2 daily run (separate step; a failure never touches the original run)
    backtest     walk-forward backtest
"""

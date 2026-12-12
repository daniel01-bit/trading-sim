# How trading-sim compares with similar AI signal projects

Written 12 Dec 2026. This is a research note only: it changes no code and no success criteria.
Facts about other projects come from their own docs, papers or one independent review (links at the
end). Vendors' performance claims are quoted as claims, not checked.

## The short version

- Almost every product in this space is built to **produce signals and trades**. trading-sim is
  built to **find out whether signals work**. That is the main difference, and it is the part worth keeping.
- The closest open-source cousin of the council is **TradingAgents** (LLM analysts, bull vs bear
  debate, risk team). Its headline results come from a 5-month backtest on 3 stocks, which an LLM
  can partly "remember". trading-sim measures its council forward only, so it cannot have that problem.
- The closest cousins of the quant side are **Freqtrade** and **Jesse**. They are far more complete
  as trading engines, and Freqtrade has an automated look-ahead check that trading-sim lacks and could copy.
- Commercial tools (**Trade Ideas Holly, TrendSpider, Tickeron, 3Commas / WunderTrading**) lead on
  product: alerts, chart overlays, entry / stop / target on every signal, broker hookups.
  None of them publish a pre-registered, forward-only scorecard against baselines.
- Today's data says nothing yet: 6 scored signal days. Quant's Brier is 0.254 against 0.253 for the
  random baseline, and the combined source's 0.205 rests on 12 signals over 3 days.

## The projects

| Project | Type | What it does | How it says it is evaluated |
| --- | --- | --- | --- |
| TradingAgents (Tauric Research) | Open source, Apache-2.0, LangGraph | Fundamentals, sentiment, news and technical analyst agents; bull and bear researchers debate; a trader proposes; a risk team (aggressive / neutral / conservative) and a portfolio manager approve. Many LLM providers; data from Yahoo Finance, Alpha Vantage, SEC EDGAR, FRED, StockTwits, Reddit. | Paper backtest, Jun to Nov 2024, AAPL / GOOGL / AMZN, against buy-and-hold, MACD, KDJ&RSI, mean reversion and SMA. Reports cumulative return 23 to 27% and Sharpe 5.6 to 8.2. |
| FinRL (AI4Finance) | Open source | Deep reinforcement learning (PPO, A2C, DDPG, TD3 and an ensemble) in Gym-style market environments, with costs and a turbulence index that halts trading. Hooks to Alpaca, IB and CCXT. | Train 2009 to mid-2020, test one year (Jul 2020 to Jun 2021) against DJIA, min-variance and equal-weight. The paper itself calls the test window bullish and notes a sim-to-real gap. |
| Freqtrade (+ FreqAI) | Open source, crypto | Full bot: strategies in Python, backtesting, hyperopt, dry-run and live trading, Telegram and web UI. FreqAI retrains ML models on a rolling basis. | Backtests, plus two tools: `lookahead-analysis` (re-runs the backtest per signal to see if indicators used future candles) and `recursive-analysis` (checks that indicators do not change with how much history is loaded). |
| Jesse | Open source, crypto | Python framework, 300+ indicators, multi-timeframe, Optuna optimisation, paper and live trading, Telegram / Slack / Discord alerts, a web dashboard, and an MCP server for AI assistants. | Backtests it says are free of look-ahead bias, plus Monte Carlo (trade-order shuffling and candle-based simulation). |
| Trade Ideas, Holly AI | Commercial, US stocks | Backtests 60+ intraday strategies every night, tunes them, and each morning shows the ones it rates most likely to profit that day; 5 to 25 trades a day with entry, stop and target. | Nightly backtests; the vendor's own stats. No public forward scorecard. |
| TrendSpider, AI Strategy Lab | Commercial | Point-and-click ML (naive Bayes, logistic regression, KNN, random forest) on chosen inputs; signals show on charts, scanners, alerts and bots. Automated trendlines and patterns. | Backtest and forward test inside the tool, run by the user. |
| Tickeron | Commercial | Pattern recognition (64 patterns), trend prediction with a confidence level, "AI robots" that trade virtual accounts. | Vendor's robot stats. One independent review scores its signal quality high but its backtesting 1.88 out of 5. |
| 3Commas / WunderTrading | Commercial, mostly crypto | Not a signal source: they turn TradingView alerts (webhook JSON) into exchange orders with stop loss, trailing stop and up to 6 take-profits. | None. They execute whatever signal they are sent. |

## Side by side with trading-sim

### 1. Architecture

| | trading-sim | Closest match |
| --- | --- | --- |
| News / LLM | 5 personas from one model vote, debate 1 round, vote again; prob = mean of final votes; 16 calls per ticker per day on 5 tickers | TradingAgents splits work by **role** (fundamentals, news, technicals, risk) instead of by personality, and only one final decision is made |
| Price / rules | 3 strategies, the best in-sample one picked each day, 30 tickers | Holly does the same pick-the-best-every-night idea with 60+ strategies; Freqtrade / Jesse let you write any number |
| Output | One number: `prob_up` over 5 days | Everyone else: a trade (direction, size, entry, stop, target) |
| Execution | Local paper broker, by design | Freqtrade, Jesse, FinRL and 3Commas go live through broker / exchange APIs |

Note: the TradingAgents layout (role-based analysts and a risk debate) is basically the "more personas
and rounds" idea that [strategies-tried.md](strategies-tried.md) has ruled out on cost. It does not
change that call. It only shows that, if the council is ever reworked, splitting by data type
(news / filings / price) tends to give more varied inputs than splitting by personality.

### 2. Indicators and strategies

trading-sim already computes most of the usual set in `quant/indicators.py`: SMA 15 to 200,
EMA 12/26 and MACD, RSI 14, ATR 14, ADX with +DI / -DI, Bollinger Bands, volume ratio, a volume
profile and Monte Carlo VaR. It has a regime-adaptive strategy, cross-sectional momentum, and
short-term reversal (`reversal`, `news_split`).

What others have that trading-sim does not: Supertrend, VWAP intraday, OBV, chart patterns
(head and shoulders, double tops: TrendSpider, Tickeron), Fibonacci / Elliott / "smart money"
concepts, and ML models on top of indicators (FreqAI, TrendSpider). None of these is a reason to add
sources. On 30 large caps, the strategies log already rules out "new indicators or ML" on overfitting
grounds, and every extra source raises the bar a winner must clear.

### 3. Honesty of evaluation (where trading-sim is ahead)

| Check | trading-sim | Others |
| --- | --- | --- |
| Forward-only measurement | Yes, every signal stored before its outcome | Mostly backtests; commercial forward stats are the vendor's own |
| Success criteria fixed in advance | Yes (README, frozen 4 Dec) | None of the projects above |
| Probability scored (Brier) | Yes | No; they report return, Sharpe, win rate |
| Beat dumb baselines | `random`, `always_up` on the same tickers and dates | TradingAgents and FinRL compare with buy-and-hold and simple rules, in backtests |
| Stock-picking vs market (SPY-relative) | Yes | Rarely |
| Error bars | 95% block bootstrap over 5-day blocks of dates | Not shown in any of them |
| Count of everything tried | [strategies-tried.md](strategies-tried.md) | Holly re-tunes 60+ strategies nightly and does not report the count against its results |
| Tradable returns (next open, adjusted) | Yes | Varies |
| News look-ahead guard | Council runs only before the next 09:30 NY open | n/a |
| LLM "memory" of the test period | Impossible: forward only | TradingAgents' test window (2024) is inside the training data of the models it used, so the backtest can be flattered by hindsight |

Sharpe ratios of 5.6 to 8.2 over five months on three mega-caps, as in the TradingAgents paper, are
the kind of result trading-sim's rules exist to catch: short window, few names, no error bars, and a
model that may already know what happened.

### 4. Product and dashboard

| Feature | Others | trading-sim today |
| --- | --- | --- |
| Buy / sell markers on candles | All commercial tools | Yes, on Today |
| Signal feed with entry, stop, target and confidence | Holly, Tickeron, TrendSpider | BUY / HOLD / SELL / WAIT and `prob_up`; no stop or target |
| Performance page (win rate, Sharpe, drawdown, equity curve) | All | Brier, hit rate, excess vs SPY with CI; no equity curve or drawdown |
| Push alerts (Telegram, mobile) | Freqtrade, Jesse, Holly, TrendSpider | None |
| Broker / exchange orders | Freqtrade, Jesse, FinRL, 3Commas | None, by design until an edge is shown |

## Gaps and ideas worth borrowing

Ordered by value for this project's goal (proving edge first, then a portfolio piece). Each would be
its own piece of work, to be agreed in the Roadmap thread first.

1. **Automated look-ahead test for the price sources** (from Freqtrade). Compute each quant /
   `reversal` signal on data cut at `as_of`, then on data that runs past it, and fail CI if the
   signal for `as_of` changes. Cheap, no API cost, and it protects the result that matters most.
2. **Calibration plot** (none of the others have it). Bucket `prob_up` into bins and plot predicted
   vs observed up-rate per source. Brier says *whether* a source is off; this shows *how*
   (overconfident, biased up). Fits the Scores tab.
3. **Equity curve and max drawdown for a simple rule** (from every product). For example "go long
   the top 5 `prob_up` names each day, 5 tranches", net of the 0.1% cost, next to SPY. Makes the
   results readable to people who do not know Brier, without changing the pass / fail criteria.
4. **Stop and target on the signal card** (from Holly, Tickeron). Display-only, from ATR (for
   example 1.5 ATR stop, 2 ATR target). Not scored, so it cannot bias the research.
5. **Daily Telegram / LINE alert** (from Freqtrade, Jesse). Post the day's signals and the running
   scoreboard after the daily run. Mainly a product and portfolio feature.
6. **Trade-order Monte Carlo** (from Jesse). Shuffle the order of scored outcomes to show how bad
   a drawdown could be by luck. Useful once n is in the hundreds.
7. **TradingAgents as an outside benchmark** (later, only if the API budget allows). Run it on the
   same 5 council tickers and record it as its own source, with its own row in the strategies log.
   It would answer "does a bigger multi-agent system beat our council?" forward, which its own paper
   does not. It costs many more LLM calls per ticker than the council, so it is not for now.

Not worth borrowing now: RL agents (FinRL) and ML strategy builders (FreqAI, TrendSpider) on 30
large caps, for the overfitting reasons in the strategies log; broker hookups and leverage before
an edge is shown.

## Where the data stands (12 Dec 2026)

Scored signals from the ledger on `collected-data`, `as_of` 27 Nov to 4 Dec (6 trading days):

| Source | n | Days | Brier | Hit rate | Brier vs SPY | Hit vs SPY |
| --- | --- | --- | --- | --- | --- | --- |
| quant | 180 | 6 | 0.254 | 62% | 0.219 | 71% |
| random | 180 | 6 | 0.253 | 56% | 0.254 | 55% |
| always_up | 180 | 6 | 0.275 | 28% | 0.251 | 51% |
| reversal | 150 | 5 | 0.247 | 57% | 0.230 | 67% |
| news_split | 90 | 3 | 0.276 | 45% | 0.300 | 29% |
| council | 12 | 3 | 0.234 | 67% | 0.266 | 33% |
| combined | 12 | 3 | 0.205 | 70% | 0.247 | 60% |

Six days is about one independent 5-day block, so none of these numbers can pass or fail a
criterion yet. `always_up` hitting 28% says the stocks mostly fell over those windows, and that
one market move drives every row. Next check-ins are at n ≥ 30 and n ≥ 60 per source, as the README says.

## Sources

- TradingAgents paper: https://arxiv.org/abs/2412.20138 (HTML: https://ar5iv.labs.arxiv.org/html/2412.20138)
- TradingAgents code: https://github.com/TauricResearch/TradingAgents
- FinRL paper: https://arxiv.org/pdf/2111.09395
- Freqtrade look-ahead analysis docs: https://codeclimate.com/github/freqtrade/freqtrade/docs/lookahead-analysis.md/source
- Freqtrade recursive analysis docs: https://codeclimate.com/github/freqtrade/freqtrade/docs/recursive-analysis.md/source
- Jesse: https://www.pypi.org/project/jesse/
- Trade Ideas, What Holly does: https://www.trade-ideas.com/hollyguide/What_Holly_Does.html
- TrendSpider AI Strategy Lab: https://trendspider.com/blog/introducing-trendspiders-ai-strategy-lab/
- Tickeron independent test (Liberated Stock Trader, which earns affiliate commissions): https://www.liberatedstocktrader.com/tickeron-lab-test-review/
- WunderTrading TradingView bots: https://wundertrading.com/journal/en/learn/article/integrating-trading-bots-with-tradingview

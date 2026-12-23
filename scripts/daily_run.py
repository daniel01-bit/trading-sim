"""Daily run (step 3): record council, quant, combined and baseline signals, then score what is due.

Usage:
    python scripts/daily_run.py                         # council on 5 names, quant on 30
    python scripts/daily_run.py --tickers NVDA,AAPL     # council on these
    python scripts/daily_run.py --no-council            # quant + baselines only, no LLM calls

The ledger path comes from TRADING_SIM_LEDGER (default: data/ledger.db).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TICKERS = "NVDA,AAPL,MSFT,AMD,TSLA"


def last_completed_session(index, now=None):
    """The latest bar whose session close is final. Uses the NYSE calendar, so early closes
    (13:00 New York on 24 Dec) and summer time are handled; a bar for a day that is not a
    session is ignored."""
    from datetime import datetime, timezone

    from trading_sim.sessions import is_final, is_session

    now = now or datetime.now(timezone.utc)
    days = [ts.date() for ts in index]
    while days and (not is_session(days[-1]) or not is_final(days[-1], now)):
        days = days[:-1]
    return days[-1]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tickers", default=os.getenv("TICKERS", DEFAULT_TICKERS), help="council tickers")
    ap.add_argument(
        "--quant-tickers",
        default=os.getenv("QUANT_TICKERS", ""),
        help="quant + baseline tickers (default: the 30-stock liquid universe); council tickers are always included",
    )
    ap.add_argument("--ledger", default=os.getenv("TRADING_SIM_LEDGER", str(ROOT / "data" / "ledger.db")))
    ap.add_argument("--no-council", action="store_true", help="skip the LLM council (quant only)")
    ap.add_argument("--rounds", type=int, default=1, help="council debate rounds")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    import yfinance as yf

    from trading_sim.daily import run_daily
    from trading_sim.ledger import Ledger
    from trading_sim.signals.schema import Source
    from trading_sim.quant.data import fetch_ohlcv
    from trading_sim.quant.universe import LIQUID_UNIVERSE_30

    quant_tickers = args.quant_tickers.split(",") if args.quant_tickers.strip() else list(LIQUID_UNIVERSE_30)

    def get_prices(ticker: str):
        return yf.Ticker(ticker).history(period="6mo", auto_adjust=True)[["Open", "Close"]]

    # Always download fresh bars once per ticker per run. The SQLite price cache counts as fresh for
    # the whole UTC day, so a run after midnight UTC (3 Dec) left the evening run on bars without
    # the new session and quant failed with "no close for as_of".
    from functools import lru_cache

    @lru_cache(maxsize=None)
    def get_ohlcv(ticker: str):
        return fetch_ohlcv(ticker, "2y", force_refresh=True)

    spy = get_prices("SPY")["Close"].dropna()
    as_of = last_completed_session(spy.index)

    async def go() -> int:
        async with AsyncExitStack() as stack:
            run_council = None
            llm_usage = None
            from datetime import datetime, timezone

            from trading_sim.daily import next_open_after
            from trading_sim.daily import news_is_current as _news_ok

            # news after the next open would describe trading we score: a look-ahead leak
            news_is_current = _news_ok(as_of, datetime.now(timezone.utc))
            if not args.no_council and not news_is_current:
                print(
                    f"::warning::the market opened after as_of {as_of} (cutoff {next_open_after(as_of).isoformat()});"
                    " skipping the council and news_split to avoid news look-ahead."
                )
            elif not args.no_council and os.getenv("GEMINI_API_KEY", "").strip():
                from trading_sim.council import config
                from trading_sim.council.llm_client import GeminiLLMClient
                from trading_sim.council.orchestrator import CouncilOrchestrator

                client = await stack.enter_async_context(
                    GeminiLLMClient(api_key=config.GEMINI_API_KEY, model_name=config.DEFAULT_MODEL)
                )
                orch = CouncilOrchestrator(llm_client=client, history_dir=config.HISTORY_DIR)

                async def _council(ticker: str):
                    return await orch.run_simulation(
                        ticker=ticker, debate_rounds=args.rounds, enable_counterfactual_lab=False, save_to_disk=True
                    )

                run_council = _council
                llm_usage = lambda: client.usage  # noqa: E731
            elif not args.no_council:
                print("::warning::GEMINI_API_KEY is not set; recording quant signals only.")

            # news_split needs headlines published since the previous close; only valid live
            get_news = news_window = None
            if news_is_current:
                from datetime import timedelta

                from trading_sim.council.data_fetcher import _parse_news_items

                prev = [ts.date() for ts in spy.index if ts.date() < as_of][-1]
                news_window = (
                    datetime.combine(prev, datetime.min.time(), timezone.utc) + timedelta(hours=20),
                    datetime.now(timezone.utc),
                )

                def get_news(ticker: str):
                    items = _parse_news_items(yf.Ticker(ticker).news or [], max_items=50)
                    out = []
                    for it in items:
                        try:
                            out.append(datetime.fromisoformat(it.published_at.replace("Z", "+00:00")))
                        except ValueError:
                            continue
                    return out

            Path(args.ledger).parent.mkdir(parents=True, exist_ok=True)
            ledger = Ledger(args.ledger)
            try:
                report = await run_daily(
                    ledger=ledger,
                    tickers=quant_tickers,
                    council_tickers=args.tickers.split(","),
                    llm_usage=llm_usage,
                    get_news=get_news,
                    news_window=news_window,
                    as_of=as_of,
                    get_ohlcv=get_ohlcv,
                    get_prices=get_prices,
                    run_council=run_council,
                )
                # a repeat run (fallback cron, late schedule) finds as_of already recorded: not a failure
                already = not ledger.list_signals(start=as_of, end=as_of, source=Source.QUANT).empty
            finally:
                ledger.close()
            print("\n".join(report.lines()))
            if any(report.recorded.values()) or report.scored:
                return 0
            if already and not any(report.failed.values()):
                print(f"as_of {as_of} was already recorded by an earlier run; nothing new to do.")
                return 0
            return 1

    return asyncio.run(go())


if __name__ == "__main__":
    sys.exit(main())

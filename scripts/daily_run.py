"""Daily run (step 3): record council, quant and combined signals, then score what is due.

Usage:
    python scripts/daily_run.py --tickers NVDA,AAPL,MSFT,AMD,TSLA
    python scripts/daily_run.py --no-council        # quant only, no LLM calls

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


def last_completed_session(index):
    """The latest session whose close is final. Before 21:00 UTC (the US close, 16:00 ET in
    winter) today's bar is still intraday, so the previous session is used instead."""
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    days = [ts.date() for ts in index]
    if days and days[-1] == now.date() and now.hour < 21:
        days = days[:-1]
    return days[-1]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tickers", default=os.getenv("TICKERS", DEFAULT_TICKERS))
    ap.add_argument("--ledger", default=os.getenv("TRADING_SIM_LEDGER", str(ROOT / "data" / "ledger.db")))
    ap.add_argument("--no-council", action="store_true", help="skip the LLM council (quant only)")
    ap.add_argument("--rounds", type=int, default=1, help="council debate rounds")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    import yfinance as yf

    from trading_sim.daily import run_daily
    from trading_sim.ledger import Ledger
    from trading_sim.quant.data import fetch_ohlcv

    def get_closes(ticker: str):
        return yf.Ticker(ticker).history(period="6mo", auto_adjust=False)["Close"]

    spy = get_closes("SPY").dropna()
    as_of = last_completed_session(spy.index)

    async def go() -> int:
        async with AsyncExitStack() as stack:
            run_council = None
            from datetime import datetime, timezone

            news_is_current = as_of == datetime.now(timezone.utc).date()
            if not args.no_council and not news_is_current:
                # today's news would describe days after as_of: a look-ahead leak for the council
                print(f"::warning::as_of {as_of} is not today (UTC); skipping the council to avoid news look-ahead.")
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
            elif not args.no_council:
                print("::warning::GEMINI_API_KEY is not set; recording quant signals only.")

            Path(args.ledger).parent.mkdir(parents=True, exist_ok=True)
            ledger = Ledger(args.ledger)
            try:
                report = await run_daily(
                    ledger=ledger,
                    tickers=args.tickers.split(","),
                    as_of=as_of,
                    get_ohlcv=lambda t: fetch_ohlcv(t, "2y"),
                    get_closes=get_closes,
                    run_council=run_council,
                )
            finally:
                ledger.close()
            print("\n".join(report.lines()))
            return 0 if any(report.recorded.values()) or report.scored else 1

    return asyncio.run(go())


if __name__ == "__main__":
    sys.exit(main())

"""v2 daily run: quant_5d (+ trade plans), follow_spy, earnings_drift, news_event, combined_v2,
and the extra data (earnings dates, VIX / sector ETFs, options IV, news items).

Runs after scripts/daily_run.py as its own workflow step, on the same ledger.

Usage:
    python scripts/daily_v2.py                # everything
    python scripts/daily_v2.py --no-llm       # no news_event calls
    python scripts/daily_v2.py --no-iv        # skip the options snapshot

Env: TRADING_SIM_LEDGER, TRADING_SIM_DATA_DIR (aux.db lives there), GEMINI_API_KEY,
NEWS_EVENT_MAX_CALLS (default 30).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ledger", default=os.getenv("TRADING_SIM_LEDGER", str(ROOT / "data" / "ledger.db")))
    ap.add_argument("--aux", default=str(Path(os.getenv("TRADING_SIM_DATA_DIR", str(ROOT / "data"))) / "aux.db"))
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--no-iv", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    from trading_sim.daily import news_is_current
    from trading_sim.ledger import Ledger
    from trading_sim.v2 import collect
    from trading_sim.v2.aux_store import AuxStore
    from trading_sim.v2.daily import Fetchers, run_daily_v2

    sys.path.insert(0, str(ROOT / "scripts"))
    from daily_run import last_completed_session

    start = f"{datetime.now(timezone.utc).year - 10}-01-01"

    # Late at night Yahoo can list today's SPY row with an empty close; only finished closes count,
    # otherwise the run aimed at a session it had no price for and crashed (17 Dec 2026).
    as_of = last_completed_session(collect.fetch_history("SPY", start=start)["close"].dropna().index)

    @lru_cache(maxsize=None)
    def history(t: str):
        return collect.fetch_history(t, start=start, want=as_of)

    now = datetime.now(timezone.utc)
    current = news_is_current(as_of, now)
    if not current:
        print(f"::warning::news is not current for as_of {as_of}; news_event skipped (look-ahead guard)")

    async def go() -> int:
        async with AsyncExitStack() as stack:
            news_event = None
            if current and not args.no_llm and os.getenv("GEMINI_API_KEY", "").strip():
                from trading_sim.council import config
                from trading_sim.council.llm_client import GeminiLLMClient
                from trading_sim.v2.news_event import run_news_event

                client = await stack.enter_async_context(
                    GeminiLLMClient(api_key=config.GEMINI_API_KEY, model_name=config.DEFAULT_MODEL))

                async def news_event(t, d, items, post, close, spy_close):
                    return await asyncio.wait_for(
                        run_news_event(client, t, d, items, datetime.now(timezone.utc), post_earnings=post,
                                       close=close, spy=spy_close), timeout=180)

            fetch = Fetchers(history=history, earnings=collect.fetch_earnings,
                             iv=None if args.no_iv else collect.fetch_iv_snapshot,
                             news=collect.fetch_news if current else None, news_event=news_event)
            Path(args.ledger).parent.mkdir(parents=True, exist_ok=True)
            ledger, aux = Ledger(args.ledger), AuxStore(args.aux)
            try:
                rep = await run_daily_v2(ledger=ledger, aux=aux, fetch=fetch, as_of=as_of, news_current=current,
                                         news_max_calls=int(os.getenv("NEWS_EVENT_MAX_CALLS", "30")))
            finally:
                ledger.close()
                aux.close()
            print("\n".join(rep.lines()))
            # a repeat run finds everything recorded already: not a failure
            return 1 if rep.failed["quant_5d"] and not rep.recorded["quant_5d"] else 0

    return asyncio.run(go())


if __name__ == "__main__":
    sys.exit(main())

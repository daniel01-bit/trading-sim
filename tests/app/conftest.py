"""No network in dashboard tests: the on-the-spot calculations return nothing unless a test fakes them."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


@pytest.fixture(autouse=True)
def _no_live_prices(monkeypatch, tmp_path):
    import app.live_lab as ll
    import app.live_quant as lq
    monkeypatch.setattr(ll, "live_candidates", lambda tk: [])
    monkeypatch.setattr(lq, "live_quant", lambda tk: None)
    # translations: nothing cached between tests, nothing written into the repo, no AI calls unless faked
    import app.translate as tl
    from app import runs
    monkeypatch.setenv(runs.RUNS_ENV, str(tmp_path / "runs"))

    def _no_ai(*a, **k):
        raise AssertionError("translate() called without a fake")

    monkeypatch.setattr(tl, "translate", _no_ai)
    # prices: no download of the price cache and no yfinance in tests
    import pandas as pd
    from app import prices
    monkeypatch.setenv("TRADING_SIM_PRICE_CACHE_URL", "")
    monkeypatch.delenv("TRADING_SIM_PRICE_CACHE", raising=False)
    monkeypatch.setattr(prices, "_from_yf", lambda tickers: pd.DataFrame(columns=["ticker", "dt", "close"]))

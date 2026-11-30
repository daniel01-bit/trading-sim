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
def _no_live_prices(monkeypatch):
    import app.live_lab as ll
    import app.live_quant as lq
    monkeypatch.setattr(ll, "live_candidates", lambda tk: [])
    monkeypatch.setattr(lq, "live_quant", lambda tk: None)

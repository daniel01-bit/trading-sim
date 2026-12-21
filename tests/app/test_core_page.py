"""The Core portfolio page, and the paper-portfolio fix (only picked plans count)."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from streamlit.testing.v1 import AppTest  # noqa: E402

from app import core_data, data  # noqa: E402
from trading_sim.core import rules as R  # noqa: E402


@pytest.fixture
def at(monkeypatch):
    monkeypatch.setenv(data.LEDGER_ENV, str(ROOT / "no-such-ledger.db"))
    monkeypatch.setenv(data.URL_ENV, "")
    monkeypatch.setenv(core_data.URL_ENV, "")
    monkeypatch.setenv(core_data.DB_ENV, str(ROOT / "no-such-core.db"))
    a = AppTest.from_file(str(ROOT / "app" / "main.py"), default_timeout=90)
    a.session_state["lang"] = "en"
    return a


def html(at) -> str:
    return " ".join(str(m.value) for m in at.markdown)


def test_shipped_backtest_covers_every_rule():
    bt = core_data.backtest()
    assert set(bt["rules"]) == set(R.RULES) == set(core_data.RULES) - {core_data.SPY_HOLD}
    assert set(R.ETFS) <= set(core_data.ASSETS)
    for r in R.RULES:
        s = core_data.curve(r, bt["curves"][r]["start"])
        assert s.iloc[0] == 1.0 and len(core_data.curve(core_data.bench_of(r), bt["curves"][r]["start"])) == len(s)


def test_allocation_adds_up():
    rows = core_data.allocation({"SPY": 0.5, "IEF": 0.2}, 1000)
    assert rows[-1][0] == "CASH" and sum(m for *_, m in rows) == pytest.approx(1000)
    assert core_data.allocation({}, 10) == [("CASH", 1.0, 10.0)]


@pytest.mark.parametrize("lang", ["en", "th"])
def test_page_before_the_first_record(at, lang):
    at.session_state["lang"] = lang
    at.run()
    at.switch_page("views/core.py").run()
    assert not at.exception, at.exception
    assert ("simply holding SPY" if lang == "en" else "การถือ SPY เฉย ๆ") in html(at)
    assert ("Holdings appear after" if lang == "en" else "รายการถือครองจะขึ้น") in html(at)


def test_page_with_a_record(at, monkeypatch, tmp_path):
    import pandas as pd

    from trading_sim.core.live import CoreStore
    db = tmp_path / "core.db"
    s = CoreStore(db)
    s.record("core_blend", date(2026, 12, 21), date(2026, 11, 30), {"SPY": 0.6, "XLK": 0.1})
    s.replace_nav("core_blend", pd.Series([0.997, 1.01], index=pd.to_datetime(["2026-12-22", "2026-12-23"])))
    s.close()
    monkeypatch.setenv(core_data.DB_ENV, str(db))
    at.session_state["lang"] = "th"  # AppTest formats select boxes in the default language
    at.run()
    at.switch_page("views/core.py").run()
    assert not at.exception, at.exception
    assert "60,000.00" in html(at) and "30,000.00" in html(at)  # 60% SPY and 30% cash of 100,000
    for rule in ("stock_mom", "spy_hold"):
        at.selectbox(key="core_rule").select(rule).run()
        assert not at.exception, at.exception


def test_portfolio_counts_only_picked_plans(at, monkeypatch, tmp_path):
    from trading_sim.ledger import Ledger
    from trading_sim.signals.schema import Signal, Source
    db = tmp_path / "ledger.db"
    led = Ledger(db)
    d0 = date(2026, 12, 14)
    for i, (sel, ret) in enumerate([(True, 0.05), (False, 0.50), (False, 0.50)]):
        plan = {"action": "buy", "entry": 100.0, "target_lo": 105.0, "target_hi": 110.0, "stop": 95.0,
                "max_hold_days": 10, "selected": sel, "size_pct": 0.08}
        sid = led.record(Signal(ticker=f"T{i}", as_of=d0, source=Source.QUANT_5D, prob_up=0.6, meta={"plan": plan}))
        led.record_trade_result(sid, {"entry_date": str(d0 + timedelta(1)), "entry_px": 100.0, "exit_date": str(d0 + timedelta(3)),
                                      "exit_px": 105.0, "exit_reason": "target", "ret": ret, "r_multiple": 1.0,
                                      "spy_ret": 0.01, "hold_days": 3})
    led.close()
    monkeypatch.setenv(data.LEDGER_ENV, str(db))
    at.run()
    at.switch_page("views/portfolio.py").run()
    assert not at.exception, at.exception
    assert "<b>+0.40%</b>" in html(at) and "Closed trades <b>1</b>" in html(at)  # 8% x 5%, not 10% x 105%
    assert "2 other buy plans" in " ".join(c.value for c in at.caption)

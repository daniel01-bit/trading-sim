"""Plain-language helpers: today's sentence, the before-you-buy checklist and money at risk."""

import pytest

from app import decide

PLAN = {"action": "buy", "entry": 100.0, "target_lo": 106.0, "target_hi": 110.0, "stop": 95.0,
        "risk_flags": [], "selected": True}


@pytest.fixture(autouse=True)
def thai(monkeypatch):
    monkeypatch.setattr(decide, "lang", lambda: "th")


def test_today_line_plan_book_and_full():
    s = decide.today_line("plan", {"BOOK": ["AAPL", "MSFT"], "BUYX": ["V"], "PASS": []}, proven=True)
    assert "2 ตัว" in s and "AAPL, MSFT" in s and "ยังไม่พิสูจน์" not in s
    s = decide.today_line("plan", {"BOOK": [], "BUYX": ["V", "MA"], "PASS": []}, proven=False)
    assert "ไม่มีตัวใหม่ต้องซื้อ" in s and "ยังไม่พิสูจน์" in s


def test_today_line_advice_and_trend():
    assert "ไม่มีสัญญาณชัด" in decide.today_line("advice", {"BUY": [], "SELL": []}, True)
    s = decide.today_line("advice", {"BUY": list("ABCDE"), "SELL": ["Z"]}, True)
    assert "ซื้อ 5 ตัว" in s and "อีก 2 ตัว" in s and "ขาย 1 ตัว" in s
    assert "ไม่ใช่สัญญาณซื้อขายรายวัน" in decide.today_line("trend", {"IN": ["A"], "OUT": ["B"]}, True)


def test_checklist_and_money():
    checks = decide.checklist(PLAN, proven=False, agree=2, others=3)
    assert [ok for ok, _ in checks] == [True, True, True, True, True, False]
    checks = decide.checklist({**PLAN, "selected": False, "risk_flags": ["high_vol"], "stop": 90.0}, True, 0, 0)
    assert [ok for ok, _ in checks] == [True, False, False, False, None, True]
    m = decide.money(PLAN, 10_000)
    assert m == pytest.approx({"stop": -500.0, "p50": 600.0, "p75": 1000.0})

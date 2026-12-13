"""New-version pieces: paper equity vs SPY, calibration table, trade plan cards, and the pages that show them."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
pytest.importorskip("streamlit")

from app import data, perf, plan  # noqa: E402


def _out(rows):
    return pd.DataFrame([{"ticker": t, "as_of": d, "source": s, "direction": dr, "prob_up": p,
                          "realized_return": r, "spy_return": sp, "up": int(r > 0)} for t, d, s, dr, p, r, sp in rows])


D1, D2, D3 = date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)


def test_cost_matches_scoring():
    from trading_sim.evaluation.scoring import ROUND_TRIP_COST
    assert perf.ROUND_TRIP_COST == ROUND_TRIP_COST


def test_equity_curve_top_n_sleeves_and_cash_days():
    out = _out([
        ("A", D1, "q", "up", 0.9, 0.10, 0.01), ("B", D1, "q", "up", 0.8, -0.05, 0.01),
        ("C", D1, "q", "up", 0.6, 0.50, 0.01),   # not in the top 2
        ("D", D1, "q", "down", 0.2, -0.9, 0.01),  # never bought
        ("A", D2, "q", "down", 0.3, 0.2, -0.02),  # no buy on D2: cash
        ("A", D3, "x", "up", 0.9, 0.3, 0.0),      # other source
    ])
    c = perf.equity_curve(out, "q", top_n=2, horizon=5)
    assert list(c["as_of"]) == [D1, D2]
    assert list(c["n_picks"]) == [2, 0]
    pick = (0.10 - 0.05) / 2 - perf.ROUND_TRIP_COST
    assert c["equity"].iloc[0] == pytest.approx(1 + pick / 5)
    assert c["equity"].iloc[1] == pytest.approx(1 + pick / 5)  # cash day
    assert c["spy_equity"].iloc[1] == pytest.approx((1 + 0.01 / 5) * (1 - 0.02 / 5))
    assert c["spy_drawdown"].iloc[1] < 0 and c["drawdown"].max() == 0
    s = perf.summary(c)
    assert s["trade_days"] == 1 and s["beat_spy_days"] == 1.0


def test_calibration_table_bins():
    out = _out([("A", D1, "q", "up", 0.9, 0.1, 0), ("B", D1, "q", "up", 0.85, -0.1, 0),
                ("C", D1, "q", "down", 0.1, -0.1, 0)])
    t = perf.calibration_table(out, "q")
    assert list(t["n"]) == [1, 2] and list(t["actual"]) == [0.0, 0.5]


PLAN = {"action": "buy", "entry": 100.0, "target_lo": 106.0, "target_hi": 110.0, "stop": 96.0, "max_hold_days": 10,
        "exit_rules": ["target", "trailing_stop", "time"], "risk_flags": ["earnings_soon"], "size_pct": 0.1}


def test_plan_levels_and_card(monkeypatch):
    lv = plan.levels(PLAN)
    assert lv["rr"] == pytest.approx(1.5) and lv["stop_pct"] == pytest.approx(-0.04)
    html = plan.plan_card("NVDA", 0.66, PLAN)
    assert "NVDA" in html and "106.00 – 110.00" in html and "96.00" in html and "ladder" in html
    assert plan.plan_of({"plan": {**PLAN, "stop": None}}) is None
    assert plan.plan_of({}) is None and plan.plan_of(None) is None


def test_plans_for_day_buys_first():
    sig = pd.DataFrame([
        {"ticker": "A", "as_of": D1, "source": "quant_5d", "prob_up": 0.4, "meta": {"plan": {**PLAN, "action": "no_buy"}}},
        {"ticker": "B", "as_of": D1, "source": "quant_5d", "prob_up": 0.6, "meta": {"plan": PLAN}},
        {"ticker": "C", "as_of": D1, "source": "quant", "prob_up": 0.9, "meta": {"plan": PLAN}},
        {"ticker": "D", "as_of": D2, "source": "quant_5d", "prob_up": 0.9, "meta": {"plan": PLAN}},
    ])
    p = plan.plans_for_day(sig, D1)
    assert list(p["ticker"]) == ["B", "A"] and list(p["is_buy"]) == [True, False]


def test_sample_v2_shapes():
    from app.sample import build_sample, build_sample_v2
    ledger, prices = build_sample()
    s, o, t = build_sample_v2(prices)
    assert set(s["source"]) == {"quant_5d"} and len(o) and len(t)
    assert set(t.columns) == set(data.TRADE_COLUMNS)
    assert set(t["exit_reason"]) <= {"target", "stop", "time"}
    assert list(o.columns) == list(ledger.list_outcomes().columns)
    ledger.close()


def test_today_shows_plans_and_results_tabs(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv(data.LEDGER_ENV, str(ROOT / "no-such-ledger.db"))
    monkeypatch.setenv(data.URL_ENV, "")
    at = AppTest.from_file(str(ROOT / "app" / "main.py"), default_timeout=90)
    at.session_state["lang"] = "en"
    at.run()
    assert not at.exception, at.exception
    html = " ".join(str(m.value) for m in at.markdown)
    assert "Trade plans (new version)" in html and "pcard" in html
    at.switch_page("views/results.py").run()
    assert not at.exception, at.exception
    html = " ".join(str(m.value) for m in at.markdown)
    assert "New version" in html and "Quant 5D" in html
    assert "Closed paper trades" in html and "Average R" in html
    assert "Worst drop from a peak" in html


def test_plan_not_in_book_is_marked():
    p = {**PLAN, "selected": False}
    html = plan.plan_card("NVDA", 0.66, p)
    assert "pcard HOLD" in html and "10" in html
    assert "pcard BUY" in plan.plan_card("NVDA", 0.66, {**PLAN, "selected": True})


def test_mid_caps_in_picker():
    from app import picker
    mid = [g for g in picker.STOCK_GROUPS if g.startswith("Mid-caps")]
    assert mid and len(picker.STOCK_GROUPS[mid[0]]) == 40 and mid[0] in picker.GROUP_TH


def test_pages_render_on_a_real_v2_ledger(tmp_path, monkeypatch):
    """A ledger written by the real v2 code (new sources, plan, trade_results) renders on Today and Results."""
    from streamlit.testing.v1 import AppTest
    from trading_sim.evaluation import score
    from trading_sim.ledger import Ledger
    from trading_sim.signals.schema import Signal, Source
    path = tmp_path / "ledger.db"
    led = Ledger(path)
    for i, tk in enumerate(["AAPL", "CROX", "MSFT"]):
        for src_, p in [(Source.QUANT_5D, 0.62 - 0.1 * i), (Source.FOLLOW_SPY, 0.55), (Source.QUANT, 0.75)]:
            meta = {"plan": {**PLAN, "action": "buy" if p >= 0.58 else "no_buy", "selected": i == 0}} \
                if src_ is Source.QUANT_5D else {}
            sid = led.record(Signal(ticker=tk, as_of=D1, source=src_, prob_up=p, confidence=0.6, meta=meta))
            led.record_outcome(sid, score(Signal(ticker=tk, as_of=D1, source=src_, prob_up=p), 0.01 * (i - 1), 0.002))
            if src_ is Source.QUANT_5D and p >= 0.58:
                led.record_trade_result(sid, {"entry_date": D2.isoformat(), "entry_px": 100.0,
                                              "exit_date": D3.isoformat(), "exit_px": 104.0, "exit_reason": "target",
                                              "ret": 0.039, "r_multiple": 1.0, "spy_ret": 0.01, "hold_days": 2,
                                              "mfe": 1.2, "mae": -0.3})
    led.close()
    monkeypatch.setenv(data.LEDGER_ENV, str(path))
    monkeypatch.setenv(data.URL_ENV, "")
    at = AppTest.from_file(str(ROOT / "app" / "main.py"), default_timeout=90)
    at.session_state["lang"] = "en"
    at.run()
    assert not at.exception, at.exception
    html = " ".join(str(m.value) for m in at.markdown)
    assert "Trade plans (new version)" in html and "AAPL" in html
    at.switch_page("views/results.py").run()
    assert not at.exception, at.exception
    html = " ".join(str(m.value) for m in at.markdown)
    assert "Quant 5D" in html and "Follow SPY" in html and "Average R" in html
    at.switch_page("views/portfolio.py").run()
    assert not at.exception, at.exception
    html = " ".join(str(m.value) for m in at.markdown)
    assert "Paper portfolio (new version)" in html and "Closed trades" in html

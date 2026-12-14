"""Trust labels, the action vocabulary, freshness, the hit-rate band and the paper portfolio."""

from __future__ import annotations

import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app import actions, charts, data  # noqa: E402
from app.views import common  # noqa: E402


def test_quant_low_is_out_of_trend_not_sell():
    code = actions.classify("quant", 0.25, 0.6, None, {})
    assert code == "OUT" and actions.kind(code) == "flat" and actions.arrow(code) == "↓"  # grey, not red: not a sell
    assert "ขาย" not in actions.label(code) or "ไม่ได้แปลว่าให้ขาย" in actions.meaning(code)
    assert actions.classify("quant", 0.75, 0.6, None, {}) == "IN"


def test_plan_vocabulary_uses_the_book():
    buy_in = {"plan": {"action": "buy", "selected": True}}
    buy_out = {"plan": {"action": "buy", "selected": False}}
    assert actions.classify("quant_5d", 0.7, 0.6, None, buy_in) == "BOOK"
    assert actions.classify("quant_5d", 0.7, 0.6, None, buy_out) == "BUYX"
    assert actions.classify("quant_5d", 0.4, 0.6, None, {"plan": {"action": "no_buy"}}) == "PASS"


def test_every_green_or_red_has_an_arrow():
    for code in actions.CODES:
        if actions.kind(code) in ("up", "down"):
            assert actions.arrow(code) in ("↑", "↓"), code
            assert actions.chip(code).startswith(actions.arrow(code))


def test_fresh_state():
    fri_night = datetime(2026, 12, 11, 23, 30, tzinfo=timezone.utc)
    sat = datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc)
    mon_morning = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
    assert common.fresh_state(date(2026, 12, 11), fri_night) == "ok"
    assert common.fresh_state(date(2026, 12, 10), fri_night) == "late"
    assert common.fresh_state(date(2026, 12, 11), sat) == "ok"
    assert common.fresh_state(date(2026, 12, 11), mon_morning) == "ok"
    assert common.fresh_state(date(2026, 12, 9), mon_morning) == "old"
    assert common.fresh_state(None, mon_morning) == "old"


def test_hit_over_time_band_contains_rate():
    rows = []
    for i, d in enumerate(pd.bdate_range("2026-11-02", periods=8)):
        for k in range(5):
            rows.append({"source": "quant", "as_of": d.date(), "hit": float((i + k) % 3 != 0)})
    rows.append({"source": "quant", "as_of": date(2026, 11, 2), "hit": None})
    tb = charts.hit_over_time(pd.DataFrame(rows), "quant")
    assert len(tb) == 8 and tb["n"].iloc[-1] == 40
    assert ((tb["lo"] <= tb["hit"]) & (tb["hit"] <= tb["hi"])).all()
    assert (tb["hi"] - tb["lo"]).iloc[-1] < (tb["hi"] - tb["lo"]).iloc[0]
    fig = charts.fig_hit_over_time(tb, "Quant", "#2E5A88", 0.55, "bar", "coin")
    assert len(fig.data) == 3


def test_portfolio_and_screener_on_sample(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv(data.LEDGER_ENV, str(ROOT / "no-such-ledger.db"))
    monkeypatch.setenv(data.URL_ENV, "")
    at = AppTest.from_file(str(ROOT / "app" / "main.py"), default_timeout=90)
    at.session_state["lang"] = "en"
    at.run()
    assert not at.exception, at.exception
    html = " ".join(str(m.value) for m in at.markdown)
    assert "All stocks" in html and ("On trial" in html or "Too early to tell" in html) and "backtest" in html
    rows = [b for b in at.button if str(b.key).startswith("srow_btn_")]
    assert rows, "screener rows are buttons"
    last = rows[-1]
    last.click().run()
    assert not at.exception, at.exception
    assert at.session_state["scr_pick"] == last.label
    html = " ".join(str(m.value) for m in at.markdown)
    assert 'class="srow sel' in html
    at.switch_page("views/portfolio.py").run()
    assert not at.exception, at.exception
    html = " ".join(str(m.value) for m in at.markdown)
    assert "Paper portfolio (new version)" in html
    at.switch_page("views/results.py").run()
    assert not at.exception, at.exception
    html = " ".join(str(m.value) for m in at.markdown)
    assert "Right-call rate over time" in html and "Numbers and rules" in html

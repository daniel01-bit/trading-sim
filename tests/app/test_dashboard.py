"""Dashboard tests: helpers are pure; every page must render without an exception
on the sample ledger and on a real ledger file."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

pytest.importorskip("streamlit")
pytest.importorskip("plotly")

from streamlit.testing.v1 import AppTest  # noqa: E402

from app import charts, data  # noqa: E402
from app.sample import build_sample  # noqa: E402
from trading_sim.evaluation import score  # noqa: E402
from trading_sim.ledger import Ledger  # noqa: E402
from trading_sim.signals.schema import Signal, Source  # noqa: E402

MAIN = str(ROOT / "app" / "main.py")
PAGES = ["views/today.py", "views/council.py", "views/quant.py", "views/lab.py", "views/history.py", "views/guide.py",
         "views/setup.py"]


@pytest.fixture(scope="module")
def sample():
    ledger, prices = build_sample()
    yield ledger.list_signals(), ledger.list_outcomes(), prices
    ledger.close()


def test_sample_has_all_sources_and_pending(sample):
    sig, out, prices = sample
    assert set(sig["source"]) == {"council", "quant", "combined", "random", "always_up", "reversal", "news_split"}
    assert 0 < len(out) < len(sig)  # the last 5 days are still awaiting T+5
    assert "SPY" in prices and isinstance(sig["meta"].iloc[0], dict)


def test_today_table_flags_disagreement():
    d = date(2026, 11, 27)
    sig = pd.DataFrame([
        {"id": 1, "ticker": "AAA", "as_of": d, "source": "council", "direction": "up", "prob_up": 0.7},
        {"id": 2, "ticker": "AAA", "as_of": d, "source": "quant", "direction": "down", "prob_up": 0.3},
        {"id": 3, "ticker": "BBB", "as_of": d, "source": "council", "direction": "up", "prob_up": 0.6},
        {"id": 4, "ticker": "BBB", "as_of": d, "source": "quant", "direction": "flat", "prob_up": 0.5},
    ])
    t = data.today_table(sig, d).set_index("ticker")
    assert bool(t.loc["AAA", "disagree"]) and not bool(t.loc["BBB", "disagree"])


def test_calibration_and_cumulative_shapes(sample):
    _, out, _ = sample
    cal = charts.calibration_bins(out)
    assert cal["n"].sum() == len(out)
    cb = charts.cumulative_brier(out)
    last = cb.sort_values("as_of").groupby("source").last()
    expected = out.groupby("source")["brier"].mean()
    assert (last["brier"] - expected).abs().max() < 1e-12


def test_markers_sorted_and_skip_flat(sample):
    sig, _, _ = sample
    m = charts.signal_markers(sig[sig["ticker"] == "AAPL"])
    assert m == sorted(m, key=lambda x: x["time"])
    assert len(m) == int(((sig["ticker"] == "AAPL") & (sig["direction"] != "flat")).sum())


def test_fmt_date_cross_platform(monkeypatch):
    from app.views import common

    d = date(2026, 12, 1)
    monkeypatch.setattr(common, "lang", lambda: "en")
    assert common.fmt_date(d) == "Dec 1"
    assert common.fmt_date(d, year=True) == "Dec 1, 2026"
    monkeypatch.setattr(common, "lang", lambda: "th")
    assert common.fmt_date(d) == "1 ธ.ค."
    assert common.fmt_date(d, year=True) == "1 ธ.ค. 2026"


def _run(page: str, lang: str = "th") -> AppTest:
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.session_state["lang"] = lang
    at.run()
    at.switch_page(page)
    at.run()
    return at


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("lang", ["th", "en"])
def test_pages_render_on_sample(page, lang, monkeypatch):
    monkeypatch.setenv(data.LEDGER_ENV, str(ROOT / "no-such-ledger.db"))
    monkeypatch.setenv(data.URL_ENV, "")  # no download in tests
    at = _run(page, lang)
    assert not at.exception, at.exception


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_on_ledger_file(page, tmp_path, monkeypatch):
    path = tmp_path / "ledger.db"
    led = Ledger(path)
    for t, p in [("AAPL", 0.7), ("MSFT", 0.3)]:
        for src in Source:
            sid = led.record(Signal(ticker=t, as_of=date(2026, 11, 20), source=src, prob_up=p))
            led.record_outcome(sid, score(Signal(ticker=t, as_of=date(2026, 11, 20), source=src, prob_up=p),
                                          0.01, 0.005))
    led.record(Signal(ticker="AAPL", as_of=date(2026, 11, 27), source=Source.COUNCIL, prob_up=0.6))
    led.close()
    monkeypatch.setenv(data.LEDGER_ENV, str(path))
    monkeypatch.setattr(data, "fetch_prices", lambda *a, **k: None)  # no network in tests
    at = _run(page)
    assert not at.exception, at.exception


def test_key_status_reports_presence_only(monkeypatch):
    from app.keys import KEYS, is_set
    monkeypatch.setenv("GEMINI_API_KEY", "abc")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert is_set("GEMINI_API_KEY") and not is_set("OPENAI_API_KEY")
    assert is_set("OPENAI_API_KEY", {"OPENAI_API_KEY": "x"})
    assert "GEMINI_API_KEY" in {k.name for k in KEYS}
    assert not any(k.name.startswith(("ALPACA", "BINANCE")) for k in KEYS)  # nothing reads broker keys yet


def test_setup_page_never_shows_key_value(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "sk-SECRET-VALUE-123")
    monkeypatch.setenv(data.URL_ENV, "")
    at = _run("views/setup.py")
    assert not at.exception
    rendered = " ".join(str(e.value) for e in at.dataframe) + " ".join(m.value for m in at.markdown)
    assert "SECRET-VALUE" not in rendered


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_in_dark_mode(page, monkeypatch):
    from app import theme
    monkeypatch.setattr(theme, "is_dark", lambda: True)
    monkeypatch.setenv(data.LEDGER_ENV, str(ROOT / "no-such-ledger.db"))
    monkeypatch.setenv(data.URL_ENV, "")
    at = _run(page)
    assert not at.exception, at.exception


def test_baseline_brier_uses_matched_pairs_only():
    d1, d2 = date(2026, 11, 20), date(2026, 11, 21)
    out = pd.DataFrame([
        {"ticker": "A", "as_of": d1, "source": "council", "brier": 0.10},
        {"ticker": "A", "as_of": d2, "source": "council", "brier": 0.40},  # no baseline that day
    ])
    base = pd.DataFrame([
        {"ticker": "A", "as_of": d1, "source": "random", "brier": 0.30},
        {"ticker": "A", "as_of": d1, "source": "always_up", "brier": 0.20},
    ])
    b = data.baseline_brier(out, base, "council")
    assert b["random"] == 0.30 and b["always_up"] == 0.20
    assert b["council_vs_random"] == 0.10  # d2 is ignored


def test_scoreboard_requires_beating_baselines():
    src = (ROOT / "app" / "views" / "history.py").read_text(encoding="utf-8").split("\n# ---- page")[0]
    ns: dict = {}
    exec(compile(src, "scoreboard_defs", "exec"), ns)
    row = {"n": 40, "brier": 0.20, "brier_lo": 0.18, "brier_hi": 0.23, "hit_rate": 0.60, "hit_rate_lo": 0.56,
           "hit_rate_hi": 0.64, "mean_excess": 0.01, "mean_excess_lo": 0.002, "mean_excess_hi": 0.02}
    assert ns["verdict"](row, True) == "pass"
    assert ns["verdict"](row, False) == "fail"
    assert ns["verdict"](row, None) == "fail"   # cannot claim an edge without the comparison
    # the point estimate clears the bar but the interval does not: no edge
    assert ns["verdict"]({**row, "hit_rate_lo": 0.50}, True) == "fail"
    assert ns["verdict"]({**row, "brier_hi": 0.26}, True) == "fail"
    assert ns["verdict"]({**row, "mean_excess_lo": -0.001}, True) == "fail"
    assert ns["verdict"]({**row, "hit_rate_lo": float("nan")}, True) == "fail"
    assert ns["verdict"]({**row, "n": 10}, True) == "early"
    gap = {"gap": -0.02, "lo": -0.03, "hi": -0.01}
    assert ns["beats_baselines"]({"random": gap, "always_up": gap}) is True
    assert ns["beats_baselines"]({"random": gap, "always_up": {**gap, "hi": 0.001}}) is False
    assert ns["beats_baselines"]({"random": gap, "always_up": None}) is None

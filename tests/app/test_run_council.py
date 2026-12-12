"""Run council page: keys stay in the session, runs never touch the ledger, errors never echo the key."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest

from app import council_run as cr
from app import data

MAIN = str(ROOT / "app" / "main.py")


def test_parse_tickers_dedupes_caps_and_limits():
    assert cr.parse_tickers("nvda, aapl NVDA,  ,brk.b") == ["NVDA", "AAPL", "BRK.B"]
    assert len(cr.parse_tickers("A,B,C,D,E,F,G")) == cr.MAX_TICKERS
    assert cr.parse_tickers("$$$, ok") == ["OK"]


def test_server_key_only_used_locally_or_when_allowed(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "server-key")
    monkeypatch.delenv(cr.ALLOW_SERVER_KEY_ENV, raising=False)
    assert cr.resolve_key("gemini", "", "trading-sim.streamlit.app") == ("", "")
    assert cr.resolve_key("gemini", "", "localhost:8501") == ("server-key", "server")
    assert cr.resolve_key("gemini", " typed ", "x.streamlit.app") == ("typed", "typed")
    monkeypatch.setenv(cr.ALLOW_SERVER_KEY_ENV, "1")
    assert cr.resolve_key("gemini", "", "x.streamlit.app") == ("server-key", "server")
    assert cr.resolve_key("ollama", "", "x.streamlit.app")[1] == "none-needed"


def _record(ticker: str):
    vote = SimpleNamespace(agent_name="Value Investor", vote="BUY", prob_up_5d=70, confidence=8, reasoning="cheap")
    return SimpleNamespace(
        ticker=ticker, stage3_votes=[vote, vote], raw_news=[SimpleNamespace(title="headline")],
        fact_briefing=SimpleNamespace(executive_summary="summary"), final_verdict="BUY", session_id="s1",
        model_dump_json=lambda indent=2: f'{{"ticker": "{ticker}"}}',
    )


class FakeClient:
    def __init__(self, **kw):
        self.kw = kw
        self.usage = {"calls": 0, "prompt_tokens": 0, "output_tokens": 0}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return None


class FakeOrch:
    def __init__(self, llm_client):
        self.client = llm_client

    async def run_simulation(self, ticker, **kw):
        assert kw["save_to_disk"] is False and kw["enable_counterfactual_lab"] is False
        if ticker == "BAD":
            raise RuntimeError("401 invalid key sk-123")
        self.client.usage["calls"] += 3
        self.client.usage["prompt_tokens"] += 100
        return _record(ticker)


def test_run_returns_signal_and_hides_key_in_errors():
    res = cr.run("gemini", "m", "sk-123", ["NVDA", "BAD"], client_factory=FakeClient, orchestrator_cls=FakeOrch)
    ok, bad = res
    assert ok.ok and ok.signal["prob_up"] == pytest.approx(0.7) and ok.usage["calls"] == 3
    assert ok.signal["meta"]["votes"][0]["persona"] == "Value Investor"
    assert not bad.ok and "sk-123" not in bad.error and "•••" in bad.error


def test_recommend_actions():
    up = [{"vote": "up"}] * 4 + [{"vote": "down"}]
    split = [{"vote": "up"}] * 2 + [{"vote": "down"}] * 2 + [{"vote": "flat"}]
    assert cr.recommend(0.70, 0.8, up)[0] == "BUY"
    assert cr.recommend(0.30, 0.8, [{"vote": "down"}] * 5)[0] == "SELL"
    assert cr.recommend(0.53, 0.8, up)[0] == "HOLD"
    assert cr.recommend(0.70, 0.3, up) == ("WAIT", "low_conf")
    assert cr.recommend(0.70, 0.8, split) == ("WAIT", "split")


def _fake_runner(provider, model, key, tickers, rounds, on_progress=None, base_url=None):
    on_progress("Stage 1", "votes")
    return [cr.RunResult(t, True, {"prob_up": 0.7, "confidence": 0.8,
                                   "meta": {"verdict": "BUY", "votes": [{"persona": "P", "vote": "up", "prob_up": 0.7,
                                                                         "reason": "r"}] * 5, "headlines": ["h"]}},
                         '{"x": 1}', usage={"calls": 2}, finished_utc="now") for t in tickers]


def _wait(job_id):
    import time
    from app import runs
    for _ in range(100):
        if runs.get(job_id).state != "running":
            return runs.get(job_id)
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_background_job_saves_history_and_delete(tmp_path, monkeypatch):
    from app import runs
    monkeypatch.setenv(runs.RUNS_ENV, str(tmp_path))
    job = _wait(runs.start("gemini", "m", "sk-1", ["NVDA", "AMD"], runner=_fake_runner))
    assert job.state == "done" and job.done == 2 and len(job.run_ids) == 2
    docs = runs.list_runs()
    assert {d["ticker"] for d in docs} == {"NVDA", "AMD"} and all(d["action"] == "BUY" for d in docs)
    assert "sk-1" not in "".join(f.read_text(encoding="utf-8") for f in tmp_path.iterdir())
    assert runs.session_json(docs[0]["id"]) == '{"x": 1}'
    assert runs.delete([docs[0]["id"], "../etc"]) == 1 and len(runs.list_runs()) == 1


def _page(monkeypatch, tmp_path, page="views/council.py") -> AppTest:
    from app import runs
    monkeypatch.setenv(data.LEDGER_ENV, str(ROOT / "no-such-ledger.db"))
    monkeypatch.setenv(data.URL_ENV, "")
    monkeypatch.setenv(runs.RUNS_ENV, str(tmp_path))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.run()
    at.switch_page(page)
    at.run()
    return at


def test_run_button_disabled_without_key(monkeypatch, tmp_path):
    at = _page(monkeypatch, tmp_path)
    assert not at.exception, at.exception
    assert at.button(key="run_go").disabled


def test_typed_key_runs_in_background_and_is_never_rendered(monkeypatch, tmp_path):
    seen = {}

    def runner(provider, model, key, tickers, rounds, on_progress=None, base_url=None):
        seen.setdefault("keys", set()).add(key)
        return _fake_runner(provider, model, key, tickers, rounds, on_progress, base_url)

    monkeypatch.setattr(cr, "run", runner)
    at = _page(monkeypatch, tmp_path)
    at.text_input(key="key_gemini").input("sk-SECRET-XYZ").run()
    assert not at.button(key="run_go").disabled
    at.button(key="run_go").click().run()
    from app import runs
    _wait(at.session_state["job_id"])
    at.switch_page("views/today.py").run()        # switching pages does not lose the run
    at.switch_page("views/council.py").run()
    assert not at.exception, at.exception
    assert seen["keys"] == {"sk-SECRET-XYZ"}
    shown = " ".join(str(m.value) for m in at.markdown) + " ".join(str(c.value) for c in at.caption)
    assert "SECRET" not in shown and "BUY" in shown
    assert runs.list_runs() and runs.list_runs()[0]["ticker"] == "NVDA"
    at.switch_page("views/history.py").run()
    assert not at.exception, at.exception
    assert "NVDA" in " ".join(str(m.value) for m in at.markdown)


def test_today_watchlist_filters_and_runs(monkeypatch, tmp_path):
    from app import runs
    monkeypatch.setattr(cr, "run", _fake_runner)
    monkeypatch.setenv(data.LEDGER_ENV, str(ROOT / "no-such-ledger.db"))
    monkeypatch.setenv(data.URL_ENV, "")
    monkeypatch.setenv(runs.RUNS_ENV, str(tmp_path))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.query_params["w"] = "NVDA,ZZZZ"
    at.run()
    assert not at.exception, at.exception
    rows = [m.value for m in at.markdown if "row-title" in str(m.value)]
    assert rows and all("AAPL" not in r for r in rows) and any("ZZZZ" in r for r in rows)
    assert at.button(key="watch_run").disabled          # no key yet
    at.switch_page("views/council.py").run()             # the key lives on the Council page
    at.text_input(key="key_gemini").input("sk-1").run()
    at.switch_page("views/today.py").run()
    at.button(key="watch_run").click().run()
    assert not at.exception, at.exception
    job = _wait(at.session_state["job_id"])
    assert job.tickers == ["NVDA", "ZZZZ"]


def test_watchlist_capped_at_five(monkeypatch, tmp_path):
    monkeypatch.setenv(data.LEDGER_ENV, str(ROOT / "no-such-ledger.db"))
    monkeypatch.setenv(data.URL_ENV, "")
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.query_params["w"] = "A,B,C,D,E,F,G"
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["watch"] == ["A", "B", "C", "D", "E"]
    assert at.multiselect(key="watch_sel").value == ["A", "B", "C", "D", "E"]


def test_every_page_follows_my_stocks(monkeypatch, tmp_path):
    """Quant and Council show only the picked stocks; Quant computes the ones the daily run lacks."""
    import app.live_quant as lq
    from app import runs
    calls = []

    def fake_live(tk):
        calls.append(tk)
        return {"ticker": tk, "as_of": __import__("datetime").date(2026, 1, 5), "source": "quant", "prob_up": 0.75, "confidence": 0.6,
                "direction": "up", "meta": {"strategy": "trend", "regime": "bull"}, "live": True}

    monkeypatch.setattr(lq, "live_quant", fake_live)
    monkeypatch.setenv(data.LEDGER_ENV, str(ROOT / "no-such-ledger.db"))
    monkeypatch.setenv(data.URL_ENV, "")
    monkeypatch.setenv(runs.RUNS_ENV, str(tmp_path))
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.query_params["w"] = "NVDA,ZZZZ"
    at.run()
    at.switch_page("views/quant.py").run()
    assert not at.exception, at.exception
    rows = " ".join(str(m.value) for m in at.markdown if "row-title" in str(m.value))
    assert "NVDA" in rows and "ZZZZ" in rows and "AAPL" not in rows
    assert calls == ["ZZZZ"]                      # NVDA comes from the daily run
    assert set(at.selectbox[0].options) == {"NVDA", "ZZZZ"}
    at.switch_page("views/council.py").run()
    assert not at.exception, at.exception
    assert at.multiselect(key="run_sel").value == ["NVDA", "ZZZZ"]   # run picker starts from My stocks
    picks = [s_ for s_ in at.selectbox if s_.key != "run_provider"]
    assert not picks                                                 # daily council detail is hidden by default
    at.button(key="daily_council_toggle").click().run()
    assert not at.exception, at.exception
    picks = [s_ for s_ in at.selectbox if s_.key != "run_provider"]
    assert set(picks[0].options) <= {"NVDA", "ZZZZ"}


def test_dark_mode_and_language_survive_a_run(monkeypatch, tmp_path):
    """Starting a run switches pages; the dark / language choices must stay (they live in plain keys)."""
    from app import runs
    monkeypatch.setattr(cr, "run", _fake_runner)
    monkeypatch.setenv(data.LEDGER_ENV, str(ROOT / "no-such-ledger.db"))
    monkeypatch.setenv(data.URL_ENV, "")
    monkeypatch.setenv(runs.RUNS_ENV, str(tmp_path))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.query_params["w"] = "NVDA"
    at.run()
    at.toggle(key="dark_toggle").set_value(True).run()
    at.radio(key="lang_radio").set_value("en").run()
    at.switch_page("views/council.py").run()
    at.text_input(key="key_gemini").input("sk-1").run()
    at.switch_page("views/today.py").run()
    at.button(key="watch_run").click().run()
    assert not at.exception, at.exception
    _wait(at.session_state["job_id"])
    at.run()
    assert at.session_state["dark"] is True and at.session_state["lang"] == "en"
    assert at.toggle(key="dark_toggle").value is True and at.radio(key="lang_radio").value == "en"


def test_list_runs_ignores_stray_json_files(monkeypatch, tmp_path):
    """Leftover non-run JSON files (e.g. legacy translations_th.json) must not crash Council or History."""
    from app import runs
    (tmp_path / "translations_th.json").write_text('{"Strong momentum": "โมเมนตัมแรง"}', encoding="utf-8")
    (tmp_path / "stray_list.json").write_text("[1, 2, 3]", encoding="utf-8")
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(cr, "run", _fake_runner)
    at = _page(monkeypatch, tmp_path)
    at.text_input(key="key_gemini").input("sk-1").run()
    at.button(key="run_go").click().run()
    _wait(at.session_state["job_id"])
    at.switch_page("views/council.py").run()
    assert not at.exception, at.exception
    docs = runs.list_runs()
    assert len(docs) == 1 and docs[0]["ticker"] == "NVDA"
    at.switch_page("views/history.py").run()
    assert not at.exception, at.exception


def test_daily_council_toggle_and_persona_labels(monkeypatch, tmp_path):
    """Daily council starts collapsed, toggles open/closed, and drops leading 'The ' on bar labels."""
    from trading_sim.council.personas import INVESTOR_PERSONAS

    at = _page(monkeypatch, tmp_path)
    assert not at.exception, at.exception
    assert not at.session_state.get("show_daily_council")
    at.button(key="daily_council_toggle").click().run()
    assert not at.exception, at.exception
    assert at.session_state["show_daily_council"] is True
    at.button(key="daily_council_toggle").click().run()
    assert not at.exception, at.exception
    assert at.session_state["show_daily_council"] is False

    # verify leading 'The ' is stripped for real council personas
    src = (ROOT / "app" / "views" / "council.py").read_text(encoding="utf-8")
    fn_src = src[src.index("def _persona_short"):src.index("# ---- 2.")]
    ns: dict = {}
    exec(compile(fn_src, "persona_short", "exec"), ns)
    labels = [ns["_persona_short"](p.name) for p in INVESTOR_PERSONAS]
    assert all(lbl != "The" for lbl in labels) and len(set(labels)) == len(INVESTOR_PERSONAS)

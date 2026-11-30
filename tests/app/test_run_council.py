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


def _page(monkeypatch) -> AppTest:
    monkeypatch.setenv(data.LEDGER_ENV, str(ROOT / "no-such-ledger.db"))
    monkeypatch.setenv(data.URL_ENV, "")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.run()
    at.switch_page("views/run.py")
    at.run()
    return at


def test_run_button_disabled_without_key(monkeypatch):
    at = _page(monkeypatch)
    assert not at.exception, at.exception
    run_btn = next(b for b in at.button if "Council" in b.label)
    assert run_btn.disabled


def test_typed_key_runs_and_is_never_rendered(monkeypatch):
    seen = {}

    def fake_run(provider, model, key, tickers, rounds, on_progress=None, base_url=None):
        seen.update(provider=provider, key=key, tickers=tickers)
        on_progress("Stage 1", "votes")
        return [cr.RunResult(t, True, {"prob_up": 0.6, "confidence": 0.7,
                                       "meta": {"verdict": "BUY", "votes": [], "headlines": ["h"]}},
                             "{}", usage={"calls": 2}, finished_utc="now") for t in tickers]

    monkeypatch.setattr(cr, "run", fake_run)
    at = _page(monkeypatch)
    at.text_input(key="key_gemini").input("sk-SECRET-XYZ").run()
    at.text_input(key="run_tickers").input("nvda, amd").run()
    next(b for b in at.button if "Council" in b.label).click().run()
    assert not at.exception, at.exception
    assert seen == {"provider": "gemini", "key": "sk-SECRET-XYZ", "tickers": ["NVDA", "AMD"]}
    shown = " ".join(str(m.value) for m in at.markdown) + " ".join(str(c.value) for c in at.caption)
    assert "SECRET" not in shown and "NVDA" in shown

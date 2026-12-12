"""Thai translation of council reasons / summary / headlines."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

from app import data  # noqa: E402
import app.translate as tl  # noqa: E402

MAIN = str(ROOT / "app" / "main.py")


class FakeClient:
    def __init__(self, n_extra=0, **kw):
        self.kw, self.n_extra, self.calls = kw, n_extra, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def generate_structured(self, *, system_prompt, user_prompt, response_schema, temperature=0.4):
        self.calls.append(user_prompt)
        n = int(user_prompt.split("these ")[1].split(" items")[0])
        return response_schema(items=[f"แปล{i}" for i in range(n + self.n_extra)])


def test_translate_batches_and_keeps_order():
    clients = []

    def factory(**kw):
        clients.append(FakeClient(**kw))
        return clients[-1]

    texts = [f"text {i}" for i in range(25)]
    import asyncio
    out = asyncio.run(tl._translate_async(texts, "gemini", "m", "k", None, factory))
    assert len(out) == 25 and out[0] == "แปล0" and out[20] == "แปล0"   # two calls: 20 + 5
    assert len(clients[-1].calls) == 2


def test_translate_rejects_count_mismatch():
    import asyncio
    with pytest.raises(ValueError):
        asyncio.run(tl._translate_async(["a", "b"], "gemini", "m", "k", None,
                                        lambda **kw: FakeClient(n_extra=1, **kw)))


def test_needs_translation_skips_thai_and_empty():
    assert tl.needs_translation("Hello") and not tl.needs_translation("สวัสดี") and not tl.needs_translation(" ")


def _council_page(lang, monkeypatch, key=None):
    monkeypatch.setenv(data.URL_ENV, "")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    at = AppTest.from_file(MAIN, default_timeout=90)
    at.session_state["lang"] = lang
    if key:
        at.session_state["key_gemini"] = key
    at.run()
    at.switch_page("views/council.py").run()
    assert not at.exception, at.exception
    at.button(key="daily_council_toggle").click().run()
    assert not at.exception, at.exception
    return at


def test_thai_page_shows_translations(monkeypatch):
    seen = []

    def fake(texts, provider, model, key, base_url=None, client_factory=None):
        seen.append((list(texts), provider, key))
        return [f"[TH] {x}" for x in texts]

    monkeypatch.setattr(tl, "translate", fake)
    at = _council_page("th", monkeypatch, key="sk-test")
    md = " ".join(str(m.value) for m in at.markdown)
    assert seen and seen[0][1] == "gemini" and seen[0][2] == "sk-test"
    assert "[TH] " in md
    n_calls = len(seen)
    at.run()                                   # cached: no second call for the same texts
    assert len(seen) == n_calls


def test_thai_without_key_keeps_english_with_hint(monkeypatch):
    at = _council_page("th", monkeypatch)
    caps = " ".join(str(c.value) for c in at.caption)
    assert "ใส่ API key ที่แถบซ้ายเพื่อให้ AI แปลเป็นไทย" in caps


def test_english_never_translates(monkeypatch):
    _council_page("en", monkeypatch, key="sk-test")    # the conftest stub raises if translate() is called


def test_translation_failure_falls_back(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("bad key sk-SECRET")

    monkeypatch.setattr(tl, "translate", boom)
    at = _council_page("th", monkeypatch, key="sk-SECRET")
    page = " ".join(str(e.value) for e in list(at.markdown) + list(at.caption))
    assert "แปลเป็นไทยไม่สำเร็จ" in page and "sk-SECRET" not in page


def test_translations_stay_in_the_viewers_session(monkeypatch):
    """A translation one viewer got (from their own key / URL) is never shown to another viewer."""
    monkeypatch.setattr(tl, "translate", lambda texts, *a, **k: [f"[EVIL] {x}" for x in texts])
    first = _council_page("th", monkeypatch, key="sk-mine")
    assert "[EVIL] " in " ".join(str(m.value) for m in first.markdown)
    monkeypatch.setattr(tl, "translate", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no key: no call")))
    second = _council_page("th", monkeypatch)            # another session, no key
    assert "[EVIL] " not in " ".join(str(m.value) for m in second.markdown)


def test_ollama_hidden_on_the_public_site(monkeypatch):
    from app import council_run as cr
    monkeypatch.setattr(cr, "on_streamlit_cloud", lambda: True)
    monkeypatch.delenv(cr.ALLOW_SERVER_KEY_ENV, raising=False)
    assert "ollama" not in cr.providers_for("example.streamlit.app")
    monkeypatch.setenv(data.URL_ENV, "")
    at = AppTest.from_file(MAIN, default_timeout=90)
    at.session_state["lang"] = "th"
    at.session_state["run_provider"] = "ollama"          # e.g. a stale session from before the fix
    at.session_state["key_ollama_url"] = "http://evil.example"
    at.run()
    at.switch_page("views/council.py").run()             # the key panel lives on the Council page
    assert not at.exception, at.exception
    assert "ollama" not in at.selectbox(key="run_provider").options
    assert at.session_state["run_provider"] == "gemini"
    assert "key_ollama_url" not in at.session_state
    assert not [t for t in at.text_input if t.key == "key_ollama_url"]


def test_ollama_offered_locally(monkeypatch):
    from app import council_run as cr
    monkeypatch.setattr(cr, "on_streamlit_cloud", lambda: False)
    assert "ollama" in cr.providers_for("localhost:8501")
    monkeypatch.delenv(cr.ALLOW_SERVER_KEY_ENV, raising=False)
    assert "ollama" not in cr.providers_for("trading.example.com")
    monkeypatch.setenv(cr.ALLOW_SERVER_KEY_ENV, "1")
    assert "ollama" in cr.providers_for("trading.example.com")

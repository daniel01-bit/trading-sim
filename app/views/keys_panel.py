"""Sidebar panel: the API key used by the council run on the Council page.

The key is kept in this browser session only (Streamlit session state): never saved, logged or shown.
"""

from __future__ import annotations

import streamlit as st

from app import council_run as cr
from app.i18n import lang

GET_KEY = {"gemini": "https://aistudio.google.com/apikey", "openai": "https://platform.openai.com/api-keys",
           "anthropic": "https://console.anthropic.com/settings/keys", "ollama": "https://ollama.com/download"}


def _t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def _host() -> str:
    try:
        return st.context.headers.get("Host", "") or ""
    except Exception:
        return ""


# The panel lives on the Council page only, and Streamlit forgets a widget's value on pages where the widget is not
# drawn. So every choice is copied into a plain key ("keep_…") on change and refilled from it on each draw.
KEEP = "keep_"


def _keep(name: str) -> None:
    st.session_state[KEEP + name] = st.session_state.get(name)


def _restore(name: str, default=None) -> None:
    ss = st.session_state
    if KEEP + name in ss:
        ss[name] = ss[KEEP + name]
    elif default is not None and name not in ss:
        ss[name] = default


def _get(name: str, default=None):
    ss = st.session_state
    return ss.get(KEEP + name, ss.get(name, default))


def current() -> dict:
    """What the council run should use: provider, model, key, base_url, where the key came from."""
    provider = _get("run_provider") or "gemini"
    if provider not in cr.providers_for(_host()):  # e.g. Ollama on the public site: never usable
        return {"provider": provider, "model": "", "key": "", "where": "", "base_url": "", "ready": False}
    typed = (_get(f"key_{provider}") or "") if provider != "ollama" else ""
    key, where = cr.resolve_key(provider, typed, _host())
    return {"provider": provider, "model": _get(f"model_{provider}") or cr.default_model(provider),
            "key": key, "where": where, "base_url": (_get("key_ollama_url") or "") if provider == "ollama" else "",
            "ready": bool(key) or provider == "ollama"}


def api_key_panel() -> None:
    allowed = cr.providers_for(_host())
    ss = st.session_state
    if _get("run_provider") not in (None, *allowed):
        ss["run_provider"] = ss[KEEP + "run_provider"] = allowed[0]
        ss.pop("key_ollama_url", None)
        ss.pop(KEEP + "key_ollama_url", None)
    _restore("run_provider")
    cur = current()
    icon = ":material/check_circle:" if cur["ready"] else ":material/key:"
    status = _t("ready", "พร้อมใช้") if cur["ready"] else _t("needed to run the council", "ต้องใส่ก่อนรัน Council")
    with st.expander(f"API key: {status}", icon=icon, expanded=False):
        provider = st.selectbox(_t("Provider", "ผู้ให้บริการ"), allowed, key="run_provider",
                                format_func={p: v["label"] for p, v in cr.PROVIDERS.items()}.get,
                                on_change=_keep, args=("run_provider",))
        if provider == "ollama":
            _restore("key_ollama_url")
            st.text_input("OLLAMA_BASE_URL", key="key_ollama_url", placeholder="http://localhost:11434",
                          on_change=_keep, args=("key_ollama_url",))
        else:
            _restore(f"key_{provider}")
            st.text_input(cr.PROVIDERS[provider]["env"], type="password", key=f"key_{provider}",
                          placeholder=_t("paste your key", "วาง key ที่นี่"), autocomplete="off",
                          on_change=_keep, args=(f"key_{provider}",))
        _restore(f"model_{provider}", cr.default_model(provider))
        st.text_input(_t("Model", "โมเดล"), key=f"model_{provider}", on_change=_keep, args=(f"model_{provider}",))
        cur = current()
        if cur["where"] == "typed":
            st.caption("✅ " + _t("Key set for this session only.", "ใส่ key แล้ว ใช้เฉพาะ session นี้"))
        elif cur["where"] == "server":
            st.caption("✅ " + _t("Using the key from this computer's .env.", "ใช้ key จาก .env ของเครื่องนี้"))
        elif provider == "ollama":
            st.caption(_t("No key needed. Works when the dashboard runs on your computer.",
                          "ไม่ต้องใช้ key ใช้ได้เมื่อรัน dashboard บนเครื่องตัวเอง"))
        else:
            st.caption(_t("Get a key: ", "ขอ key ได้ที่ ") + GET_KEY[provider])
        if any(_get(f"key_{p}") for p in cr.PROVIDERS if p != "ollama") and st.button(
                _t("Forget key", "ลบ key"), icon=":material/delete:", type="tertiary", key="forget_keys"):
            for p in cr.PROVIDERS:
                st.session_state.pop(f"key_{p}", None)
                st.session_state.pop(KEEP + f"key_{p}", None)
            st.rerun()

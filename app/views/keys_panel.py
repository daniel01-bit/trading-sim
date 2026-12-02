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


def current() -> dict:
    """What the council run should use: provider, model, key, base_url, where the key came from."""
    ss = st.session_state
    provider = ss.get("run_provider") or "gemini"
    if provider not in cr.providers_for(_host()):  # e.g. Ollama on the public site: never usable
        return {"provider": provider, "model": "", "key": "", "where": "", "base_url": "", "ready": False}
    typed = ss.get(f"key_{provider}", "") if provider != "ollama" else ""
    key, where = cr.resolve_key(provider, typed, _host())
    return {"provider": provider, "model": ss.get(f"model_{provider}") or cr.default_model(provider),
            "key": key, "where": where, "base_url": ss.get("key_ollama_url", "") if provider == "ollama" else "",
            "ready": bool(key) or provider == "ollama"}


def api_key_panel() -> None:
    allowed = cr.providers_for(_host())
    if st.session_state.get("run_provider") not in (None, *allowed):
        st.session_state["run_provider"] = allowed[0]
        st.session_state.pop("key_ollama_url", None)
    cur = current()
    icon = ":material/check_circle:" if cur["ready"] else ":material/key:"
    with st.expander("API key", icon=icon, expanded=not cur["ready"]):
        provider = st.selectbox(_t("Provider", "ผู้ให้บริการ"), allowed, key="run_provider",
                                format_func={p: v["label"] for p, v in cr.PROVIDERS.items()}.get)
        if provider == "ollama":
            st.text_input("OLLAMA_BASE_URL", key="key_ollama_url", placeholder="http://localhost:11434")
        else:
            st.text_input(cr.PROVIDERS[provider]["env"], type="password", key=f"key_{provider}",
                          placeholder=_t("paste your key", "วาง key ที่นี่"), autocomplete="off")
        st.text_input(_t("Model", "โมเดล"), value=cr.default_model(provider), key=f"model_{provider}")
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
        if any(st.session_state.get(f"key_{p}") for p in cr.PROVIDERS if p != "ollama") and st.button(
                _t("Forget key", "ลบ key"), icon=":material/delete:", type="tertiary", key="forget_keys"):
            for p in cr.PROVIDERS:
                st.session_state.pop(f"key_{p}", None)
            st.rerun()

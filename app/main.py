"""Entry point: streamlit run app/main.py

Shared sidebar (filters, language) and navigation. Each page reads the filtered
frames from st.session_state["ctx"].
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import streamlit as st  # noqa: E402

from app import data, theme  # noqa: E402
from app.i18n import tr  # noqa: E402

st.set_page_config(page_title="trading-sim", page_icon="📈", layout="wide", initial_sidebar_state="expanded")
theme.inject()
st.session_state.setdefault("lang", "th")

frames = data.load()

with st.sidebar:
    theme.brand("trading-sim", tr("brand_sub"))
    st.radio(tr("language"), ["th", "en"], key="lang", horizontal=True,
             format_func=lambda v: "ไทย" if v == "th" else "English")
    st.caption("🌓 " + tr("theme_hint"))
    st.markdown(f"**{tr('filters')}**")
    sig = frames.signals
    if sig.empty:
        start = end = None
        tickers: list[str] = []
        sources = data.SOURCES
    else:
        lo, hi = sig["as_of"].min(), sig["as_of"].max()
        picked = st.date_input(tr("date_range"), value=(lo, hi), min_value=lo, max_value=hi)
        start, end = (picked if isinstance(picked, tuple) and len(picked) == 2 else (lo, hi))
        tickers = st.multiselect(tr("tickers"), sorted(sig["ticker"].unique()))
        sources = st.multiselect(tr("sources"), data.SOURCES, default=data.SOURCES, format_func=tr)
    if frames.mode == "sample":
        st.warning(tr("sample_mode"))
    else:
        st.caption(f"{tr('ledger_mode')}: `{frames.path}`")

if start is not None:
    st.session_state["ctx"] = {
        "frames": frames,
        "signals": data.apply_filters(frames.signals, start, end, tickers, sources),
        "outcomes": data.apply_filters(frames.outcomes, start, end, tickers, sources),
        "sources": sources,
    }
else:
    st.session_state["ctx"] = {"frames": frames, "signals": frames.signals,
                               "outcomes": frames.outcomes, "sources": sources}

pages = [
    st.Page("views/today.py", title=tr("nav_today"), icon="🗓️", default=True),
    st.Page("views/council.py", title=tr("nav_council"), icon="🏛️"),
    st.Page("views/quant.py", title=tr("nav_quant"), icon="📐"),
    st.Page("views/scoreboard.py", title=tr("nav_scoreboard"), icon="🎯"),
    st.Page("views/setup.py", title=tr("nav_setup"), icon="🔑", url_path="setup"),
]
nav = st.navigation(pages)
if frames.mode == "sample":
    st.caption("⚠️ " + tr("sample_mode"))
nav.run()

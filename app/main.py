"""Entry point: streamlit run app/main.py

Shared sidebar (language, collapsible filters) and navigation. Each page reads the
filtered frames from st.session_state["ctx"].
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

st.set_page_config(page_title="trading-sim", page_icon="📈", layout="wide", initial_sidebar_state="auto")
theme.inject()
st.session_state.setdefault("lang", "th")
st.logo(str(ROOT / "app" / "static" / "logo.svg"), size="large")

frames = data.load()

pages = [
    st.Page("views/today.py", title=tr("nav_today"), icon=":material/today:", default=True),
    st.Page("views/council.py", title=tr("nav_council"), icon=":material/forum:"),
    st.Page("views/quant.py", title=tr("nav_quant"), icon=":material/monitoring:"),
    st.Page("views/scoreboard.py", title=tr("nav_scoreboard"), icon=":material/target:"),
    st.Page("views/run.py", title=tr("nav_run"), icon=":material/play_circle:", url_path="run"),
    st.Page("views/setup.py", title=tr("nav_setup"), icon=":material/key:", url_path="setup"),
]
nav = st.navigation(pages)
uses_filters = nav.url_path not in ("setup", "run")

sig = frames.signals
start = end = None
tickers: list[str] = []
sources = list(data.SOURCES)
with st.sidebar:
    st.radio(tr("language"), ["th", "en"], key="lang", horizontal=True, label_visibility="collapsed",
             format_func=lambda v: "ไทย" if v == "th" else "English")
    if uses_filters and not sig.empty:
        with st.expander(tr("filters"), icon=":material/tune:"):
            lo, hi = sig["as_of"].min(), sig["as_of"].max()
            picked = st.date_input(tr("date_range"), value=(lo, hi), min_value=lo, max_value=hi)
            start, end = (picked if isinstance(picked, tuple) and len(picked) == 2 else (lo, hi))
            tickers = st.multiselect(tr("tickers"), sorted(sig["ticker"].unique()))
            sources = st.multiselect(tr("sources"), data.SOURCES, default=data.SOURCES,
                                     format_func={s: tr(s) for s in data.SOURCES}.get) or sources
    st.caption(tr("theme_hint"))
    if frames.mode == "sample":
        st.caption(":orange[" + tr("sample_mode") + "]")

if start is not None:
    st.session_state["ctx"] = {
        "frames": frames,
        "signals": data.apply_filters(frames.signals, start, end, tickers, sources),
        "outcomes": data.apply_filters(frames.outcomes, start, end, tickers, sources),
        "baselines": data.apply_filters(frames.outcomes, start, end, tickers, data.BASELINES),
        "sources": sources,
    }
else:
    st.session_state["ctx"] = {"frames": frames, "signals": frames.signals[frames.signals["source"].isin(sources)],
                               "outcomes": frames.outcomes[frames.outcomes["source"].isin(sources)]
                               if not frames.outcomes.empty else frames.outcomes,
                               "baselines": frames.outcomes[frames.outcomes["source"].isin(data.BASELINES)]
                               if not frames.outcomes.empty else frames.outcomes,
                               "sources": sources}
nav.run()

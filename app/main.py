"""Entry point: streamlit run app/main.py

Pinned top bar (dark mode, language), sidebar (API key, collapsible filters) and navigation. Each page reads the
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

from app import data, runs, theme  # noqa: E402
from app.views.keys_panel import api_key_panel  # noqa: E402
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
    st.Page("views/history.py", title=tr("nav_history"), icon=":material/history:", url_path="history"),
    st.Page("views/setup.py", title=tr("nav_setup"), icon=":material/key:", url_path="setup"),
]
nav = st.navigation(pages)
uses_filters = nav.url_path not in ("setup", "history")

sig = frames.signals
start = end = None
tickers: list[str] = []
sources = list(data.SOURCES)
# pinned top-right: dark mode + language, on every page
with st.container(key="topbar", horizontal=True):
    st.toggle(tr("dark_mode"), key="dark_mode", value=theme.base_is_dark())
    st.radio(tr("language"), ["th", "en"], key="lang", horizontal=True, label_visibility="collapsed",
             format_func=lambda v: "ไทย" if v == "th" else "EN")

with st.sidebar:
    api_key_panel()
    _job = runs.get(st.session_state.get("job_id"))
    if _job is not None and _job.state == "running":
        st.caption(f"⏳ Council: {_job.current or '…'} ({_job.done}/{len(_job.tickers)})")
    if uses_filters and not sig.empty:
        with st.expander(tr("filters"), icon=":material/tune:"):
            lo, hi = sig["as_of"].min(), sig["as_of"].max()
            picked = st.date_input(tr("date_range"), value=(lo, hi), min_value=lo, max_value=hi, format="DD/MM/YYYY")
            start, end = (picked if isinstance(picked, tuple) and len(picked) == 2 else (lo, hi))
            tickers = st.multiselect(tr("tickers"), sorted(sig["ticker"].unique()), placeholder=tr("all_tickers"))
            sources = st.multiselect(tr("sources"), data.SOURCES, default=data.SOURCES,
                                     format_func={s: tr(s) for s in data.SOURCES}.get) or sources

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

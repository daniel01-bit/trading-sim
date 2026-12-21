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


def _drop_stale_src_modules() -> None:
    """After a redeploy the server process can keep old trading_sim and app modules in memory, so
    new names (e.g. scoreboard.CI_COLUMNS, common.fresh_html) fail to import. When any file under
    src/trading_sim or app/ is newer than our last load, forget those modules so they import fresh."""
    if "streamlit.testing" in sys.modules:  # AppTest shares one process across tests: nothing is stale there
        return
    import time
    # app/ too: on Streamlit Cloud a redeploy can leave old app.* modules in memory as well
    # (13 Dec: "cannot import name fresh_html" from a cached app.views.common after PR #32)
    try:
        newest = max(p.stat().st_mtime for d in (ROOT / "src" / "trading_sim", ROOT / "app") for p in d.rglob("*.py"))
    except (OSError, ValueError):
        return
    loaded = getattr(sys, "_trading_sim_loaded_at", None)
    if loaded is not None and newest > loaded:
        # app modules hold references into the old ones, so they go too (except runs: it tracks live jobs)
        for name in [n for n in sys.modules if n.split(".")[0] in ("trading_sim", "app") and n != "app.runs"]:
            del sys.modules[name]
        st.cache_data.clear()
    if loaded is None or newest > loaded:
        sys._trading_sim_loaded_at = time.time()


_drop_stale_src_modules()

from app import data, runs, theme  # noqa: E402
from app.i18n import tr  # noqa: E402

st.set_page_config(page_title="trading-sim", page_icon="📈", layout="wide", initial_sidebar_state="auto")
theme.inject()
st.session_state.setdefault("lang", "th")
st.logo(str(ROOT / "app" / "static" / "logo.svg"), size="large")

frames = data.load()

# "My stocks": picked on Today, followed by every page; kept in the link as ?w=NVDA,AAPL
if "watch" not in st.session_state:
    _raw = st.query_params.get("w", "")
    st.session_state["watch"] = list(dict.fromkeys(x.strip().upper() for x in _raw.split(",") if x.strip()))[:5]
watch = list(st.session_state["watch"])
if watch:
    st.query_params["w"] = ",".join(watch)

pages = {
    tr("sec_signals"): [
        st.Page("views/today.py", title=tr("nav_today"), icon=":material/today:", default=True),
        st.Page("views/core.py", title=tr("nav_core"), icon=":material/savings:", url_path="core"),
        st.Page("views/council.py", title=tr("nav_council"), icon=":material/forum:"),
        st.Page("views/quant.py", title=tr("nav_quant"), icon=":material/monitoring:"),
    ],
    tr("sec_results"): [
        st.Page("views/results.py", title=tr("nav_results"), icon=":material/insights:", url_path="results"),
        st.Page("views/portfolio.py", title=tr("nav_portfolio"), icon=":material/account_balance_wallet:",
                url_path="portfolio"),
        st.Page("views/history.py", title=tr("nav_history"), icon=":material/history:", url_path="history"),
        st.Page("views/lab.py", title=tr("nav_lab"), icon=":material/science:", url_path="lab"),
    ],
    tr("sec_more"): [
        st.Page("views/guide.py", title=tr("nav_guide"), icon=":material/menu_book:", url_path="guide"),
        st.Page("views/setup.py", title=tr("nav_setup"), icon=":material/key:", url_path="setup"),
    ],
}
nav = st.navigation(pages)
uses_filters = nav.url_path not in ("setup", "history", "guide", "core")

sig = frames.signals
start = end = None
tickers: list[str] = []
sources = list(data.SOURCES)
# pinned top-right: dark mode + language, on every page
with st.container(key="topbar", horizontal=True):
    # The choices live in plain keys ("dark", "lang"); the widgets are refilled from them on every run. Widget keys
    # alone were lost when a council run switched pages, which flipped dark mode back to light.
    ss = st.session_state
    from app.views.common import fresh_html
    st.markdown(fresh_html(frames.signals, frames.mode), unsafe_allow_html=True)
    ss["dark_toggle"] = theme.is_dark()
    st.toggle(tr("dark_mode"), key="dark_toggle", on_change=lambda: ss.update(dark=ss["dark_toggle"]))
    ss["lang_radio"] = ss["lang"]
    st.radio(tr("language"), ["th", "en"], key="lang_radio", horizontal=True, label_visibility="collapsed",
             on_change=lambda: ss.update(lang=ss["lang_radio"]),
             format_func=lambda v: "ไทย" if v == "th" else "EN")

with st.sidebar:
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

    with st.expander("คำศัพท์" if st.session_state.get("lang") == "th" else "Words used here", icon=":material/help:"):
        from app import decide
        st.markdown(decide.glossary_html(), unsafe_allow_html=True)
    if watch:
        st.caption("⭐ " + tr("watch_active") + " " + ", ".join(watch))
    if frames.mode == "sample":
        st.caption(":orange[" + tr("sample_mode") + "]")

if start is not None:
    st.session_state["ctx"] = {
        "frames": frames,
        "signals": data.apply_filters(frames.signals, start, end, tickers, sources),
        "outcomes": data.apply_filters(frames.outcomes, start, end, tickers, sources),
        "baselines": data.apply_filters(frames.outcomes, start, end, tickers, data.BASELINES),
        "candidates": data.apply_filters(frames.outcomes, start, end, tickers, data.CANDIDATES),
        "candidate_signals": data.apply_filters(frames.signals, start, end, tickers, data.CANDIDATES),
        "sources": sources,
    }
else:
    st.session_state["ctx"] = {"frames": frames, "signals": frames.signals[frames.signals["source"].isin(sources)],
                               "outcomes": frames.outcomes[frames.outcomes["source"].isin(sources)]
                               if not frames.outcomes.empty else frames.outcomes,
                               "baselines": frames.outcomes[frames.outcomes["source"].isin(data.BASELINES)]
                               if not frames.outcomes.empty else frames.outcomes,
                               "candidates": frames.outcomes[frames.outcomes["source"].isin(data.CANDIDATES)]
                               if not frames.outcomes.empty else frames.outcomes,
                               "candidate_signals": frames.signals[frames.signals["source"].isin(data.CANDIDATES)]
                               if not frames.signals.empty else frames.signals,
                               "sources": sources}
# every source (new version included), filtered by date and ticker only: Results and the trade plans pick from these
_c = st.session_state["ctx"]
_every = list(dict.fromkeys(data.SOURCES + data.V2_SOURCES + data.CANDIDATES + data.BASELINES + data.EXTRA_BASELINES))
_trades = frames.trades if frames.trades is not None else data.empty_trades()
if start is not None:
    _c["all_signals"] = data.apply_filters(frames.signals, start, end, tickers, _every)
    _c["all_outcomes"] = data.apply_filters(frames.outcomes, start, end, tickers, _every)
    _c["trades"] = data.apply_filters(_trades, start, end, tickers, _every)
else:
    _c["all_signals"], _c["all_outcomes"], _c["trades"] = frames.signals, frames.outcomes, _trades
if watch:  # every page follows My stocks
    for _k in ("signals", "outcomes", "baselines", "candidates", "candidate_signals", "all_signals", "all_outcomes",
               "trades"):
        if not _c[_k].empty:
            _c[_k] = _c[_k][_c[_k]["ticker"].isin(watch)]
nav.run()

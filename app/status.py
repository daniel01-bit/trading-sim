"""Trust labels for every signal source, shown wherever its signals appear.

proven   = met every pre-registered criterion on its whole 95% range (README)
no_edge  = has enough scored signals (n >= 30) and did not
early    = fewer than 30 scored signals so far
trial    = a research candidate or a new-version source: scored, never proven yet

New-version sources also carry what the 2017-2026 walk-forward backtest found (reports/backtest-v2-2026-12-13.md):
no edge. That note stays until their forward record says otherwise.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import data
from app.i18n import lang

LABELS = {
    "proven": ("Proven", "พิสูจน์แล้ว"),
    "no_edge": ("No edge found", "ไม่พบ edge"),
    "early": ("Too early to tell", "ข้อมูลยังไม่พอ"),
    "trial": ("On trial", "ทดลอง"),
}
KIND = {"proven": "up", "no_edge": "down", "early": "warn", "trial": "warn"}
BACKTEST_NOTE = {s: ("2017-2026 backtest: no edge", "backtest 2017-2026: ยังไม่พบ edge") for s in data.V2_SOURCES}


def _t(pair: tuple[str, str]) -> str:
    return pair[1] if lang() == "th" else pair[0]


@st.cache_data(ttl=3600, show_spinner=False)
def statuses(outcomes: pd.DataFrame) -> dict[str, str]:
    """source -> proven | no_edge | early | trial, from all scored outcomes."""
    from app.scores import cached_scores
    from app.verdict import beats_baselines, verdict
    if outcomes is None or outcomes.empty:
        return {}
    base = outcomes[outcomes["source"].isin(data.BASELINES)]
    srcs = [s for s in data.SOURCES + data.V2_SOURCES + data.CANDIDATES if s in set(outcomes["source"])]
    if not srcs:
        return {}
    sb, gaps = cached_scores(outcomes[outcomes["source"].isin(srcs)], base, tuple(srcs))
    out = {}
    for _, r in sb.iterrows():
        v = verdict(r, beats_baselines(gaps.get(r["source"])))
        if v == "pass":
            out[r["source"]] = "proven"
        elif r["source"] in data.CANDIDATES or r["source"] in data.V2_SOURCES:
            out[r["source"]] = "trial" if v != "early" else "early"
        else:
            out[r["source"]] = "no_edge" if v == "fail" else "early"
    return out


def label(code: str | None) -> str:
    return _t(LABELS.get(code or "early", LABELS["early"]))


def note(source: str) -> str:
    return _t(BACKTEST_NOTE[source]) if source in BACKTEST_NOTE else ""


def badge_html(source: str, code: str | None) -> str:
    from app import theme
    kind = KIND.get(code or "early", "warn")
    extra = note(source)
    title = f' title="{theme.esc(extra)}"' if extra else ""
    return f'<span class="pill pill-{kind}"{title}>{theme.esc(label(code))}</span>'

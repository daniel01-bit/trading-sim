"""Scoreboard: per-source Brier / hit-rate / excess against the pre-registered criteria."""

from __future__ import annotations

import math

import streamlit as st

from app import charts, data, theme
from app.i18n import tr
from app.views.common import ctx, source_names
from trading_sim.evaluation import scoreboard

# Pre-registered in the project plan and README; do not change after results exist.
MIN_N = 30
BRIER_MAX = 0.24
HIT_MIN = 0.55
EXCESS_MIN = 0.0


def verdict(row) -> str:
    """'early' | 'pass' | 'fail'."""
    if row["n"] < MIN_N:
        return "early"
    ok = (row["brier"] <= BRIER_MAX
          and not math.isnan(row["hit_rate"]) and row["hit_rate"] > HIT_MIN
          and not math.isnan(row["mean_excess"]) and row["mean_excess"] > EXCESS_MIN)
    return "pass" if ok else "fail"


c = ctx()
out = c["outcomes"]
st.title(tr("sb_title"))
st.caption(tr("sb_criteria"))

if out.empty:
    st.info(tr("no_outcomes"))
    st.stop()

sb = scoreboard(out)
sb = sb.set_index("source").reindex([s for s in data.SOURCES if s in set(sb["source"])]).reset_index()
cards = []
for _, r in sb.iterrows():
    v = verdict(r)
    label = {"early": tr("too_early"), "pass": tr("pass"), "fail": tr("fail")}[v]
    kind = {"early": "warn", "pass": "up", "fail": "down"}[v]
    hit = "–" if math.isnan(r["hit_rate"]) else f"{r['hit_rate']:.0%}"
    exc = "–" if math.isnan(r["mean_excess"]) else f"{r['mean_excess']:+.2%}"
    st.markdown(
        f"#### {tr(r['source'])} &nbsp; {theme.pill(label, kind)} "
        f"{theme.pill(f'n {int(r.n)}/{MIN_N}', 'flat')}",
        unsafe_allow_html=True,
    )
    theme.kpi_row([
        (tr("brier"), f"{r['brier']:.3f}", f"≤ {BRIER_MAX}"),
        (tr("hit_rate"), hit, f"> {HIT_MIN:.0%}"),
        (tr("mean_excess"), exc, "> 0"),
        (tr("n"), str(int(r["n"])), f"≥ {MIN_N}"),
    ])

names = source_names()
st.plotly_chart(charts.fig_cumulative_brier(out, names, tr("brier_over_time")), use_container_width=True)
left, right = st.columns(2, gap="medium")
with left:
    st.plotly_chart(charts.fig_calibration(out, names, tr("calibration"), tr("predicted"), tr("actual"),
                                           tr("perfect")), use_container_width=True)
with right:
    st.plotly_chart(charts.fig_cumulative_excess(out, names, tr("cum_excess")), use_container_width=True)

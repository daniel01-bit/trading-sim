"""Scoreboard: one-line answer to "is there an edge?", then one row per source with ✓/✗ per criterion."""

from __future__ import annotations

import math

import streamlit as st

from app import charts, data, theme
from app.i18n import tr
from app.views.common import axis_labels, ctx, source_names
from trading_sim.evaluation import scoreboard

# Pre-registered in the project plan and README; do not change after results exist.
MIN_N = 30
BRIER_MAX = 0.24
HIT_MIN = 0.55
EXCESS_MIN = 0.0


def checks(row) -> dict[str, bool | None]:
    """Per-criterion result; None when the metric is undefined (no non-flat signals)."""
    hit, exc = row["hit_rate"], row["mean_excess"]
    return {
        "n": row["n"] >= MIN_N,
        "brier": row["brier"] <= BRIER_MAX,
        "hit": None if math.isnan(hit) else hit > HIT_MIN,
        "excess": None if math.isnan(exc) else exc > EXCESS_MIN,
    }


def verdict(row) -> str:
    """'early' | 'pass' | 'fail'."""
    c = checks(row)
    if not c["n"]:
        return "early"
    return "pass" if all(c[k] is True for k in ("brier", "hit", "excess")) else "fail"


def overall(sb) -> tuple[str, list[str]]:
    """'edge' (with passing sources) | 'none' | 'early'."""
    v = {r["source"]: verdict(r) for _, r in sb.iterrows()}
    winners = [s for s, x in v.items() if x == "pass"]
    if winners:
        return "edge", winners
    if v and all(x == "fail" for x in v.values()):
        return "none", []
    return "early", []


c = ctx()
out = c["outcomes"]
if out.empty:
    st.info(tr("no_outcomes"))
    st.stop()

sb = scoreboard(out)
sb = sb.set_index("source").reindex([s for s in data.SOURCES if s in set(sb["source"])]).reset_index()
state, winners = overall(sb)
min_n = int(sb["n"].min())
headline = {"edge": f"{tr('verdict_edge')}: " + ", ".join(tr(w) for w in winners),
            "none": tr("verdict_none"), "early": tr("verdict_early")}[state]

with st.container(key="hero_score"):
    theme.hero_number(tr("sb_title"), headline, f"{tr('lowest_n')} {min_n}/{MIN_N}", align="left")
    days = sorted(out["as_of"].unique())
    counts = data.per_day(out, days)
    theme.hero_bars(counts, axis_labels(days), highlight=len(days) - 1,
                    tag=str(counts[-1]), title=tr("scored_per_day"))
    theme.hero_meta(theme.esc(tr("sb_criteria")), "")

with st.container(key="sheet_sources"):
    theme.sheet_head(tr("sources_title"))
    items = []
    for _, r in sb.iterrows():
        v = verdict(r)
        chip = {"early": tr("too_early"), "pass": tr("pass"), "fail": tr("fail")}[v]
        kind = {"early": "warn", "pass": "up", "fail": "down"}[v]
        hit = "–" if math.isnan(r["hit_rate"]) else f"{r['hit_rate']:.0%}"
        exc = "–" if math.isnan(r["mean_excess"]) else f"{r['mean_excess']:+.2%}"
        sub = f"Brier {r['brier']:.3f} · Hit {hit} · Excess {exc}"
        ck = checks(r)
        labels = {"n": f"n ≥ {MIN_N}", "brier": f"Brier ≤ {BRIER_MAX}", "hit": f"Hit > {HIT_MIN:.0%}",
                  "excess": "Excess > 0"}
        chips = "".join(
            f'<span class="check {"ok" if ok else ("no" if ok is False else "")}">'
            f'{"✓" if ok else ("✗" if ok is False else "–")} {labels[k]}</span>'
            for k, ok in ck.items()
        )
        frac = min(1.0, r["n"] / MIN_N)
        items.append(theme.row_html(tr(r["source"]), sub, chip, kind, frac, theme.pal().ACCENT,
                                    f"{int(r['n'])}/{MIN_N}", f'<div class="checks">{chips}</div>'))
    theme.rows(items)

with st.container(key="sheet_charts"):
    with st.expander(tr("details_charts"), icon=":material/insights:"):
        names = source_names()
        st.plotly_chart(charts.fig_cumulative_brier(out, names, tr("brier_over_time")), use_container_width=True)
        st.plotly_chart(charts.fig_calibration(out, names, tr("calibration"), tr("predicted"), tr("actual"),
                                               tr("perfect")), use_container_width=True)
        st.plotly_chart(charts.fig_cumulative_excess(out, names, tr("cum_excess")), use_container_width=True)

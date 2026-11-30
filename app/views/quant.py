"""Quant: which strategy and regime produced each quant signal, and paper equity per source."""

from __future__ import annotations

import streamlit as st

from app import charts, theme
from app.i18n import tr
from app.views.common import bar_color, ctx, fmt_date, source_names

c = ctx()
sig = c["signals"]
q = sig[sig["source"] == "quant"]
if q.empty:
    st.info(tr("no_data"))
    st.stop()

latest_day = q["as_of"].max()
latest = q[q["as_of"] == latest_day]
latest = latest.assign(conv=(latest["prob_up"] - 0.5).abs()).sort_values("conv", ascending=False)


def meta_of(r) -> dict:
    return r["meta"] if isinstance(r.get("meta"), dict) else {}


with st.container(key="hero_quant"):
    a, big = st.columns([1, 2], vertical_alignment="center")
    with a:
        ticker = st.selectbox(tr("ticker"), latest["ticker"].tolist(), label_visibility="collapsed")
    r = latest[latest["ticker"] == ticker].iloc[0]
    m = meta_of(r)
    with big:
        theme.hero_number(tr("quant_prob"), f"{r['prob_up']:.2f}",
                          f"{tr(r['direction'])} · {m.get('regime', '–')} · {fmt_date(latest_day, year=True)}")
    probs = m.get("strategy_probs") or {}
    if probs:
        names = list(probs)
        chosen = names.index(m["strategy"]) if m.get("strategy") in names else None
        theme.hero_bars([probs[n] for n in names], names, highlight=chosen,
                        tag=f"{m.get('strategy', '')} {probs[names[chosen]]:.2f}" if chosen is not None else "",
                        scale=1.0, midline="0.50")

with st.container(key="sheet_quant"):
    theme.sheet_head(tr("all_tickers"), fmt_date(latest_day, year=True))
    items = []
    for _, x in latest.iterrows():
        mm = meta_of(x)
        sub = theme.esc(" · ".join(v for v in [mm.get("strategy"), mm.get("regime")] if v) or tr("no_detail"))
        items.append(theme.row_html(
            x["ticker"], sub, f"{tr(x['direction'])} {x['prob_up']:.2f}",
            {"up": "up", "down": "down"}.get(x["direction"], ""), x["prob_up"], bar_color(x["direction"]),
            f"{x['prob_up']:.0%}",
        ))
    theme.rows(items)

out = c["outcomes"]
if not out.empty:
    with st.container(key="sheet_equity"):
        with st.expander(tr("equity_title"), icon=":material/show_chart:"):
            st.caption(tr("equity"))
            st.plotly_chart(charts.fig_cumulative_excess(out, source_names(), ""), use_container_width=True)

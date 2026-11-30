"""Quant: which strategy and regime produced each quant signal, and paper equity per source."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from app import charts, theme
from app.i18n import tr
from app.views.common import ctx, direction_pill, source_names

c = ctx()
sig = c["signals"]
q = sig[sig["source"] == "quant"].sort_values(["as_of", "ticker"], ascending=[False, True])

st.title(tr("quant_title"))
if q.empty:
    st.info(tr("no_data"))
    st.stop()

latest = q[q["as_of"] == q["as_of"].max()]
rows = []
for _, r in latest.iterrows():
    m = r["meta"] if isinstance(r.get("meta"), dict) else {}
    rows.append({tr("ticker"): r["ticker"], tr("strategy"): m.get("strategy", "–"),
                 tr("regime"): m.get("regime", "–"), "prob_up": round(r["prob_up"], 2),
                 tr("direction"): tr(r["direction"])})
st.caption(f"{tr('as_of')} {q['as_of'].max()}")
st.dataframe(rows, hide_index=True, use_container_width=True)

ticker = st.selectbox(tr("ticker"), latest["ticker"].tolist())
r = latest[latest["ticker"] == ticker].iloc[0]
m = r["meta"] if isinstance(r.get("meta"), dict) else {}
st.markdown(f"**{ticker}** {direction_pill(r['direction'])} {theme.pill(m.get('regime', '–'), 'warn')}",
            unsafe_allow_html=True)
probs = m.get("strategy_probs") or {}
if probs:
    names = list(probs)
    fig = go.Figure(go.Bar(
        x=[probs[n] - 0.5 for n in names], y=names, orientation="h", base=0.5,
        marker_color=[theme.pal().FOREST if probs[n] >= 0.5 else theme.pal().OXBLOOD for n in names],
        hovertemplate="%{y}: %{customdata:.2f}<extra></extra>", customdata=[probs[n] for n in names],
    ))
    fig.add_vline(x=0.5, line=dict(color=theme.pal().INK_MUTED, dash="dot"))
    fig.update_layout(**theme.plotly_layout(title=tr("strategy_probs"), height=260))
    fig.update_xaxes(range=[0, 1])
    st.plotly_chart(fig, use_container_width=True)
else:
    st.caption(tr("no_detail"))

st.subheader(tr("equity_title"))
st.caption(tr("equity"))
out = c["outcomes"]
if out.empty:
    st.info(tr("no_outcomes"))
else:
    st.plotly_chart(charts.fig_cumulative_excess(out, source_names(), ""), use_container_width=True)

"""Council: persona votes, headlines and debate summary behind a council signal."""

from __future__ import annotations

import html

import streamlit as st

from app import theme
from app.i18n import tr
from app.views.common import ctx, direction_pill, price_chart

c = ctx()
sig = c["signals"]
sig = sig[sig["source"] == "council"].sort_values(["as_of", "ticker"], ascending=[False, True])

st.title(tr("council_title"))
if sig.empty:
    st.info(tr("no_data"))
    st.stop()

labels = {i: f"{r.as_of} · {r.ticker} · {tr(r.direction)} {r.prob_up:.2f}" for i, r in sig.iterrows()}
pick = st.selectbox(tr("pick_signal"), list(labels), format_func=labels.get)
row = sig.loc[pick]
meta = row["meta"] if isinstance(row.get("meta"), dict) else {}

st.markdown(
    f"### {html.escape(row['ticker'])} &nbsp; {direction_pill(row['direction'])} "
    f"{theme.pill(f'prob_up {row.prob_up:.2f}', 'navy')} "
    f"{theme.pill(f'conf {row.confidence:.2f}', 'flat')}",
    unsafe_allow_html=True,
)

left, right = st.columns([3, 2], gap="large")
with left:
    st.subheader(tr("votes"))
    votes = meta.get("votes") or []
    if not votes:
        st.caption(tr("no_detail"))
    for v in votes:
        d = v.get("vote", "flat")
        prob = v.get("prob_up")
        prob_txt = theme.pill(f"{prob:.2f}", "flat") if isinstance(prob, (int, float)) else ""
        st.markdown(
            f'<div class="vote-card"><div class="vote-head"><span class="vote-name">'
            f'{html.escape(str(v.get("persona", "?")))}</span><span>{direction_pill(d)} {prob_txt}</span></div>'
            f'<div class="vote-reason">{html.escape(str(v.get("reason", "")))}</div></div>',
            unsafe_allow_html=True,
        )
with right:
    st.subheader(tr("headlines"))
    heads = meta.get("headlines") or []
    if heads:
        st.markdown("\n".join(f"- {h}" for h in heads))
    else:
        st.caption(tr("no_detail"))
    st.subheader(tr("summary"))
    st.markdown(meta.get("summary") or f"_{tr('no_detail')}_")

st.subheader(tr("price_chart"))
price_chart(row["ticker"], c["signals"][c["signals"]["source"] == "council"])

with st.expander(tr("history")):
    st.dataframe(sig.drop(columns=["meta"], errors="ignore"), hide_index=True, use_container_width=True)

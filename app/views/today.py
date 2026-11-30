"""Today: the latest signals from every source side by side."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import data, theme
from app.i18n import tr
from app.views.common import ctx, price_chart

c = ctx()
signals, outcomes = c["signals"], c["outcomes"]

st.title(tr("today_title"))
if signals.empty:
    st.info(tr("no_data"))
    st.stop()

dates = sorted(signals["as_of"].unique(), reverse=True)
as_of = st.selectbox(tr("as_of"), dates, index=0)
table = data.today_table(signals, as_of)
pend = data.pending(signals, outcomes)
scored = outcomes.groupby("source").size() if not outcomes.empty else pd.Series(dtype=int)
min_scored = int(scored.reindex(c["sources"]).fillna(0).min()) if len(c["sources"]) else 0

theme.kpi_row([
    (tr("kpi_today"), str(int((signals["as_of"] == as_of).sum())), str(as_of)),
    (tr("kpi_pending"), str(len(pend)), ""),
    (tr("kpi_scored"), f"{min_scored}/30", tr("too_early") if min_scored < 30 else ""),
    (tr("kpi_disagree"), str(int(table["disagree"].sum())), ""),
])

show = pd.DataFrame({tr("ticker"): table["ticker"]})
for s in c["sources"]:
    if f"{s}_prob" in table:
        show[tr(s)] = [f"{tr(d)} · {p:.2f}" if pd.notna(p) else "–"
                       for d, p in zip(table[f"{s}_dir"], table[f"{s}_prob"])]
flags = table["disagree"].tolist()


def _hl(row):
    return [f"background-color: #F6EBDC" if flags[row.name] else "" for _ in row]


st.dataframe(show.style.apply(_hl, axis=1), hide_index=True, use_container_width=True)
st.caption(tr("disagree_note"))

st.subheader(tr("price_chart"))
ticker = st.selectbox(tr("ticker"), table["ticker"].tolist())
price_chart(ticker, signals)

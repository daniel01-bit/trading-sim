"""Today: one big number, signals per day, and every ticker's lead signal as a row."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import data, theme
from app.i18n import tr
from app.views.common import (arrow, axis_labels, bar_color, ctx, fmt_date, freshness_line,
                              price_chart)

MIN_N = 30

c = ctx()
signals, outcomes = c["signals"], c["outcomes"]
if signals.empty:
    st.info(tr("no_data"))
    st.stop()

days = sorted(signals["as_of"].unique())
scored = outcomes.groupby("source").size() if not outcomes.empty else pd.Series(dtype=int)
min_scored = int(scored.reindex(c["sources"]).fillna(0).min()) if c["sources"] else 0

with st.container(key="hero_today"):
    left, right = st.columns([1, 1], vertical_alignment="center")
    with left:
        labels = {d: fmt_date(d, year=True) for d in days}  # resolved now, not inside format_func
        as_of = st.selectbox(tr("as_of"), list(reversed(days)), index=0, label_visibility="collapsed",
                             format_func=labels.get)
    n_day = int((signals["as_of"] == as_of).sum())
    with right:
        theme.hero_number("", f"{n_day} {tr('signals_word')}",
                          f"{tr('scored_progress')} {min_scored}/{MIN_N} · {tr('lowest_n')}")
    up_share = data.up_share_per_day(signals, days)
    i = days.index(as_of)
    theme.hero_bars(up_share, axis_labels(days), highlight=i, tag=f"{up_share[i]:.0%} {tr('up_share')}",
                    scale=1.0, title=tr("up_share_title"))
    freshness_line(signals)

day = signals[signals["as_of"] == as_of]
table = data.today_table(signals, as_of).set_index("ticker")
lead = data.lead_signal(day)
lead = lead.assign(conv=(lead["prob_up"] - 0.5).abs()).sort_values("conv", ascending=False)

TOP = 10
with st.container(key="sheet_today"):
    theme.sheet_head(tr("today_title"), tr("by_conviction"))
    show_all = len(lead) <= TOP or st.toggle(f"{tr('show_all')} ({len(lead)})", key="today_all")
    shown = lead if show_all else lead.head(TOP)
    items = []
    for r in shown.itertuples():
        parts = []
        for s in ["council", "quant"]:
            if s != r.source and f"{s}_prob" in table.columns and pd.notna(table.at[r.ticker, f"{s}_prob"]):
                d = table.at[r.ticker, f"{s}_dir"]
                parts.append(f'{tr(s)} <span class="{d}">{arrow(d)} {table.at[r.ticker, f"{s}_prob"]:.2f}</span>')
        if bool(table.at[r.ticker, "disagree"]):
            parts.append(f'<span class="warn">⚠ {tr("disagree_tag")}</span>')
        sub = f"{tr(r.source)}" + (" · " + " · ".join(parts) if parts else "")
        kind = {"up": "up", "down": "down"}.get(r.direction, "")
        items.append(theme.row_html(
            r.ticker, sub, f"{tr(r.direction)} {r.prob_up:.2f}", kind,
            r.prob_up, bar_color(r.direction), f"{r.prob_up:.0%}",
        ))
    theme.rows(items)

    # progress toward the pre-registered sample size
    frac = min(1.0, min_scored / MIN_N)
    theme.rows([theme.row_html(
        tr("scored_progress"), tr("progress_sub"), f"{min_scored}/{MIN_N}", "warn" if frac < 1 else "up",
        frac, theme.pal().ACCENT, f"{frac:.0%}",
    )])

with st.container(key="sheet_chart"):
    theme.sheet_head(tr("price_chart"))
    a, b = st.columns([1, 2], vertical_alignment="bottom")
    with a:
        ticker = st.selectbox(tr("ticker"), lead["ticker"].tolist())
    with b:
        show = st.segmented_control(tr("show_sources"), c["sources"], default=["combined"]
                                    if "combined" in c["sources"] else c["sources"][:1],
                                    selection_mode="multi", format_func={s: tr(s) for s in c["sources"]}.get)
    price_chart(ticker, signals, show or [])

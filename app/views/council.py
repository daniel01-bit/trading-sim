"""Council: pick a ticker and a date; see the council's probability, each persona's vote,
the headlines that passed Gate 5 and the debate summary."""

from __future__ import annotations

import streamlit as st

from app import theme
from app.i18n import tr
from app.views.common import bar_color, ctx, fmt_date, price_chart

c = ctx()
allsig = c["signals"]
sig = allsig[allsig["source"] == "council"]
if sig.empty:
    st.info(tr("no_data"))
    st.stop()

with st.container(key="hero_council"):
    a, b, big = st.columns([1, 1, 2], vertical_alignment="center")
    with a:
        ticker = st.selectbox(tr("ticker"), sorted(sig["ticker"].unique()), label_visibility="collapsed")
    dates = sorted(sig.loc[sig["ticker"] == ticker, "as_of"].unique(), reverse=True)
    with b:
        labels = {d: fmt_date(d, year=True) for d in dates}  # resolved now, not inside format_func
        as_of = st.selectbox(tr("date"), dates, label_visibility="collapsed", format_func=labels.get)
    row = sig[(sig["ticker"] == ticker) & (sig["as_of"] == as_of)].iloc[0]
    meta = row["meta"] if isinstance(row.get("meta"), dict) else {}
    votes = meta.get("votes") or []
    usage = meta.get("llm_usage") or {}
    tok = (usage.get("prompt_tokens") or 0) + (usage.get("output_tokens") or 0)
    usage_txt = f" · {usage.get('calls', 0)} {tr('llm_calls')} · {tok:,} {tr('tokens')}" if usage else ""
    with big:
        theme.hero_number(tr("council_prob"), f"{row['prob_up']:.2f}",
                          f"{tr(row['direction'])} · conf {row['confidence']:.2f}{usage_txt}")
    if votes:
        probs = [float(v.get("prob_up", 0.5)) for v in votes]
        strongest = max(range(len(probs)), key=lambda i: abs(probs[i] - 0.5))
        theme.hero_bars(probs, [str(v.get("persona", "?")).split()[0] for v in votes], highlight=strongest,
                        tag=f"{probs[strongest]:.2f}", scale=1.0, midline="0.50")

with st.container(key="sheet_votes"):
    theme.sheet_head(tr("votes"), f"{len(votes)} personas")
    if not votes:
        st.caption(tr("no_detail"))
    items = []
    for v in votes:
        d = v.get("vote", "flat")
        prob = v.get("prob_up")
        reason = str(v.get("reason", ""))
        short = reason if len(reason) <= 90 else reason[:87] + "…"
        has_p = isinstance(prob, (int, float))
        items.append(theme.row_html(
            str(v.get("persona", "?")), theme.esc(short), f"{tr(d)}" + (f" {prob:.2f}" if has_p else ""),
            {"up": "up", "down": "down"}.get(d, ""), prob if has_p else None, bar_color(d),
            f"{prob:.0%}" if has_p else "",
        ))
    theme.rows(items)
    if any(len(str(v.get("reason", ""))) > 90 for v in votes):
        with st.expander(tr("read_reasons")):
            for v in votes:
                st.markdown(f"**{v.get('persona', '?')}** · {tr(v.get('vote', 'flat'))}\n\n{v.get('reason', '')}")

with st.container(key="sheet_news"):
    theme.sheet_head(tr("headlines"))
    heads = meta.get("headlines") or []
    st.markdown("\n".join(f"- {h}" for h in heads) if heads else f"_{tr('no_detail')}_")
    theme.sheet_head(tr("summary"))
    st.markdown(meta.get("summary") or f"_{tr('no_detail')}_")

with st.container(key="sheet_council_chart"):
    theme.sheet_head(tr("price_chart"), ticker)
    price_chart(ticker, allsig, ["council"])

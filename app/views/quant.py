"""Quant: price-only strategies (no AI, no news). Which strategy and regime produced each signal,
how much of the stock the strategy holds, and paper equity. Follows My stocks; stocks the daily run
does not cover are computed on the spot."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import actions, charts, theme
from app.i18n import lang, tr
from app.live_quant import live_quant
from app.views.common import ctx, fmt_date, source_names


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def holding(prob: float) -> tuple[str, str]:
    """prob_up = 0.5 + 0.25 * (2w - 1): turn it back into how much the strategy holds."""
    w = max(0.0, min(1.0, (prob - 0.25) / 0.5))
    if w <= 0.02:
        return t("Not holding", "ไม่ถือ"), "down"
    if w >= 0.98:
        return t("Fully invested", "ถือเต็ม"), "up"
    return t(f"Holding {w:.0%}", f"ถือ {w:.0%}"), "warn"


c = ctx()
watch = list(st.session_state.get("watch") or [])
sig = c["signals"]
q = sig[sig["source"] == "quant"] if not sig.empty else sig

st.caption(t(
    "Quant uses no AI and reads no news: 4 rule-based strategies are tested on 2 years of daily prices "
    "(fees and slippage included), the best one on the first 70% is used, and how much of the stock it holds "
    "today becomes the number: not holding = 0.25, half = 0.50, fully invested = 0.75. "
    "ADX = how strong the trend is (above 25 = strong).",
    "Quant ไม่ใช้ AI และไม่อ่านข่าว ใช้ 4 กลยุทธ์แบบสูตรทดสอบกับราคาย้อนหลัง 2 ปี (รวมค่าธรรมเนียม) "
    "เลือกกลยุทธ์ที่ดีที่สุดในช่วง 70% แรก แล้วดูว่าวันนี้กลยุทธ์นั้นถือหุ้นอยู่เท่าไร: ไม่ถือ = 0.25 "
    "ถือครึ่งหนึ่ง = 0.50 ถือเต็ม = 0.75 · ADX = ความแรงของเทรนด์ (เกิน 25 = แรง)",
))

rows = []
if not q.empty:
    latest_day = q["as_of"].max()
    rows = q[q["as_of"] == latest_day].to_dict("records")
missing = [w for w in watch if w not in {r["ticker"] for r in rows}]
if missing:
    with st.spinner(t(f"Computing quant for {', '.join(missing)}…", f"กำลังคำนวณ Quant ของ {', '.join(missing)}…")):
        for tk in missing:
            live = live_quant(tk)
            if live is not None:
                rows.append(live)
            else:
                st.caption(t(f"Could not load prices for {tk}.", f"โหลดราคาของ {tk} ไม่ได้"))
if not rows:
    st.info(tr("no_data"))
    st.stop()

latest = pd.DataFrame(rows)
latest = latest.assign(conv=(latest["prob_up"] - 0.5).abs()).sort_values("conv", ascending=False)


def meta_of(r) -> dict:
    return r["meta"] if isinstance(r.get("meta"), dict) else {}


with st.container(key="hero_quant"):
    a, big = st.columns([1, 2], vertical_alignment="center")
    with a:
        ticker = st.selectbox(tr("ticker"), latest["ticker"].tolist(), label_visibility="collapsed")
    r = latest[latest["ticker"] == ticker].iloc[0]
    m = meta_of(r)
    label, _ = holding(float(r["prob_up"]))
    act = actions.classify("quant", float(r["prob_up"]))
    with big:
        theme.hero_number(tr("quant_prob"), actions.chip(act, float(r["prob_up"])),
                          f"{label}, {m.get('strategy', '–')}, {m.get('regime', '–')}, {fmt_date(r['as_of'], year=True)}"
                          + (" · " + t("computed now", "คำนวณสด") if r.get("live") is True else ""))
    probs = m.get("strategy_probs") or {}
    if probs:
        names = list(probs)
        chosen = names.index(m["strategy"]) if m.get("strategy") in names else None
        theme.hero_bars([probs[n] for n in names], names, highlight=chosen,
                        tag=t("chosen", "ที่เลือกใช้") + f" {probs[names[chosen]]:.2f}" if chosen is not None else "",
                        scale=1.0, midline="0.50",
                        title=t("What each strategy would hold today (0.25 none · 0.75 full)",
                                "แต่ละกลยุทธ์จะถือหุ้นนี้แค่ไหนวันนี้ (0.25 ไม่ถือ · 0.75 ถือเต็ม)"))

with st.container(key="sheet_quant"):
    theme.sheet_head(t("My stocks", "หุ้นที่สนใจ") if watch else tr("all_tickers"),
                     fmt_date(latest["as_of"].max(), year=True))
    items = []
    TOP = 12
    show_all = len(latest) <= TOP or st.toggle(f"{tr('show_all')} ({len(latest)})", key="quant_all")
    for _, x in (latest if show_all else latest.head(TOP)).iterrows():
        mm = meta_of(x)
        parts = [v for v in [mm.get("strategy"), mm.get("regime")] if v]
        if x.get("live") is True:
            parts.append(t("computed now, not scored", "คำนวณสด ไม่นับคะแนน"))
        label, _kind = holding(float(x["prob_up"]))
        sub = f"<b>{theme.esc(label)}</b>, " + theme.esc(", ".join(parts) or tr("no_detail"))
        act = actions.classify("quant", float(x["prob_up"]))
        items.append(theme.row_html(
            x["ticker"], sub, actions.chip(act, float(x["prob_up"])), actions.kind(act), x["prob_up"],
            {"IN": theme.pal().FOREST, "OUT": theme.pal().SLATE}.get(act, theme.pal().OCHRE),
            f"{x['prob_up']:.0%}",
        ))
    theme.rows(items)

out = c["outcomes"]
if not out.empty:
    with st.container(key="sheet_equity"):
        with st.expander(tr("equity_title"), icon=":material/show_chart:"):
            st.caption(tr("equity"))
            st.plotly_chart(charts.fig_cumulative_excess(out, source_names(), ""), width="stretch", theme=None)

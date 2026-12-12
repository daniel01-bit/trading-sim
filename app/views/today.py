"""Today: one big number, how strongly each stock points up or down, and every ticker's lead signal
with a BUY / HOLD / SELL / WAIT."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import council_run as cr
from app import data, picker, plan, runs, theme
from app.i18n import lang, tr
from app.views.common import arrow, bar_color, ctx, fmt_date, freshness_line, price_chart
from app.views.keys_panel import current as current_key

MIN_N = 30
ss = st.session_state


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def reason(source: str, prob: float, why: str) -> str:
    """Short plain reason for the row's action."""
    if source == "quant" and prob <= 0.26:
        return t("Quant strategy holds no shares", "กลยุทธ์ Quant ไม่ถือหุ้นตัวนี้")
    if source == "quant" and prob >= 0.74:
        return t("Quant strategy fully invested", "กลยุทธ์ Quant ถือเต็มที่")
    return tr(f"why_{why}")


def _watch_changed() -> None:
    ss["watch"] = list(ss["watch_sel"])
    if ss["watch"]:
        st.query_params["w"] = ",".join(ss["watch"])
    else:
        st.query_params.pop("w", None)


def _watch_add(sym: str) -> None:
    if sym not in ss["watch"] and len(ss["watch"]) < cr.MAX_TICKERS:
        ss["watch"] = ss["watch"] + [sym]
        st.query_params["w"] = ",".join(ss["watch"])


c = ctx()
signals, outcomes = c["signals"], c["outcomes"]

# ---- my stocks: the viewer picks what to follow (kept in the page link as ?w=NVDA,AAPL) -------
ss.setdefault("watch", [])
ss["watch_sel"] = list(ss["watch"])
_all = c["frames"].signals
known = sorted(set(_all["ticker"])) if not _all.empty else []
with st.container(key="sheet_watch"):
    theme.sheet_head(t("My stocks (up to 5)", "หุ้นที่ฉันสนใจ (สูงสุด 5 ตัว)"),
                     t("empty = show everything the daily run covers", "ว่างไว้ = ดูทุกหุ้นที่ระบบรันให้"))
    st.multiselect(t("Pick or type symbols", "เลือก หรือพิมพ์ชื่อย่อหุ้น"),
                   list(dict.fromkeys(known + picker.all_tickers() + ss["watch"])), key="watch_sel",
                   accept_new_options=True, on_change=_watch_changed, label_visibility="collapsed",
                   max_selections=cr.MAX_TICKERS,
                   placeholder=t("e.g. NVDA, AAPL, PTT.BK", "เช่น NVDA, AAPL, PTT.BK"))
    with st.expander(t("Add by group", "เพิ่มตามกลุ่ม"), icon=":material/lightbulb:"):
        group = st.segmented_control(
            t("Group", "กลุ่ม"), list(picker.STOCK_GROUPS), default=list(picker.STOCK_GROUPS)[0], key="watch_group",
            format_func=(picker.GROUP_TH.get if lang() == "th" else str), label_visibility="collapsed",
        ) or list(picker.STOCK_GROUPS)[0]
        with st.container(horizontal=True, gap="small"):
            for sym in picker.STOCK_GROUPS[group]:
                st.button(sym, key=f"w_{sym}", on_click=_watch_add, args=(sym,),
                          type="primary" if sym in ss["watch"] else "secondary")
    if ss["watch"]:
        key = current_key()
        todo = list(ss["watch"])
        busy = (j := runs.get(ss.get("job_id"))) is not None and j.state == "running"
        if st.button(t(f"Ask the AI council about {', '.join(todo)}", f"ให้ AI วิเคราะห์ {', '.join(todo)}"),
                     icon=":material/play_arrow:", type="primary", disabled=busy or not key["ready"],
                     key="watch_run", use_container_width=True):
            ss["picked"] = list(todo)
            ss["job_id"] = runs.start(key["provider"], key["model"], key["key"], todo, 1, base_url=key["base_url"])
            st.switch_page("views/council.py")
        if not key["ready"]:
            st.caption("🔑 " + t("Put an API key in the sidebar to ask the AI.", "ใส่ API key ที่แถบซ้ายก่อน ถึงจะให้ AI วิเคราะห์ได้"))

watch = list(ss["watch"])
if watch and not signals.empty:
    signals = signals[signals["ticker"].isin(watch)]
my_runs = {}
for d in runs.list_runs():  # newest first: keep the latest run per ticker
    if d.get("ok") and d["ticker"] not in my_runs:
        my_runs[d["ticker"]] = d

if signals.empty:
    if watch:
        with st.container(key="sheet_watch_only"):
            theme.sheet_head(t("Latest result", "ผลล่าสุด"))
            cards = []
            for tk in watch:
                d = my_runs.get(tk)
                if d is None:
                    cards.append(theme.action_card(tk, "–", "", t("No result yet. Ask the AI above.",
                                                                  "ยังไม่มีผล กดให้ AI วิเคราะห์ด้านบน")))
                else:
                    sg = d["signal"]
                    a, why = cr.recommend(sg["prob_up"], sg["confidence"], sg["meta"].get("votes"))
                    cards.append(theme.action_card(tk, a, tr(a), tr(f"why_{why}"),
                                                   f"{d['finished_utc']} · prob {sg['prob_up']:.2f}"))
            theme.action_cards(cards)
            st.caption(tr("not_advice"))
    else:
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
    day = signals[signals["as_of"] == as_of]
    lead = data.lead_signal(day)
    lead = lead.assign(conv=(lead["prob_up"] - 0.5).abs()).sort_values("conv", ascending=False)
    strongest = lead.head(16).sort_values("prob_up", ascending=False)
    theme.hero_diverging(strongest["prob_up"].astype(float).tolist(), strongest["ticker"].tolist(),
                         title=tr("ticker_bars_title"), hint=tr("ticker_bars_hint"))
    freshness_line(signals)

table = data.today_table(signals, as_of).set_index("ticker")

# ---- new version: trade plans (quant_5d meta["plan"]); hidden until that source has data for the day --------------
_all_sig = c.get("all_signals", signals)
if watch and not _all_sig.empty:
    _all_sig = _all_sig[_all_sig["ticker"].isin(watch)]
plans = plan.plans_for_day(_all_sig, as_of)
if not plans.empty:
    with st.container(key="sheet_plans"):
        buys = plans[plans["is_buy"]]
        theme.sheet_head(tr("plans_title"), (tr("sample_badge") + " · " if c["frames"].mode == "sample" else "")
                         + tr("plans_aside"))
        cards = [plan.plan_card(r.ticker, float(r.prob_up), r.plan) for r in buys.itertuples()]
        if cards:
            st.markdown(plan.plan_cards(cards), unsafe_allow_html=True)
        else:
            st.caption(t("No buy today: nothing meets the entry rules.", "วันนี้ไม่มีตัวที่เข้าเงื่อนไขซื้อ"))
        rest = plans[~plans["is_buy"]]
        if not rest.empty:
            st.caption(tr("plans_no_buy") + ": " + ", ".join(rest["ticker"]))
        st.caption(tr("plans_hint") + " " + tr("not_advice"))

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
        meta = r.meta if isinstance(getattr(r, "meta", None), dict) else {}
        action, why = cr.recommend(float(r.prob_up), float(r.confidence), meta.get("votes"))
        sub = (f"{tr(r.source)} · <b>{theme.esc(reason(r.source, float(r.prob_up), why))}</b>"
               + (" · " + " · ".join(parts) if parts else ""))
        items.append(theme.row_html(
            r.ticker, sub, f"{action} · {r.prob_up:.2f}", action,
            r.prob_up, bar_color(r.direction), f"{r.prob_up:.0%}",
        ))
    for tk in [w for w in watch if w not in set(lead["ticker"])]:
        d = my_runs.get(tk)
        if d is None:
            items.append(theme.row_html(tk, theme.esc(t("No signal this day. Ask the AI above.",
                                                        "วันนี้ไม่มีสัญญาณ กดให้ AI วิเคราะห์ด้านบน")),
                                        "–", "", None, "", ""))
            continue
        sg = d["signal"]
        a, why = cr.recommend(sg["prob_up"], sg["confidence"], sg["meta"].get("votes"))
        dd = "up" if sg["prob_up"] >= 0.5 else "down"
        items.append(theme.row_html(
            tk, theme.esc(f"{t('my run', 'ที่ฉันรัน')} {d['finished_utc']} · ") + f"<b>{theme.esc(tr('why_' + why))}</b>",
            f"{a} · {sg['prob_up']:.2f}", a, sg["prob_up"], bar_color(dd), f"{sg['prob_up']:.0%}"))
    theme.rows(items)
    st.caption(tr("not_advice"))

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

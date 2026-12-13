"""Today: a decision board (how many stocks to buy / hold / sell / wait, and which), the new version's trade plans,
then every stock grouped by action. One vocabulary everywhere (app/actions.py)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import actions
from app import council_run as cr
from app import data, picker, plan, runs, theme
from app.i18n import lang, tr
from app.views.common import arrow, bar_color, ctx, fmt_date, fmt_run, price_chart

MIN_N = 30
ss = st.session_state


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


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
watch = list(ss.get("watch") or [])

my_runs = {}
for d in runs.list_runs():  # newest first: keep the latest run per ticker
    if d.get("ok") and d["ticker"] not in my_runs:
        my_runs[d["ticker"]] = d
if watch and not signals.empty:
    signals = signals[signals["ticker"].isin(watch)]

days = sorted(signals["as_of"].unique()) if not signals.empty else []
as_of = None
rows: list[dict] = []

# ---- decision board ----------------------------------------------------------------------------------------
with st.container(key="hero_today"):
    a, b = st.columns([1, 2], vertical_alignment="center")
    with a:
        if days:
            labels = {d: fmt_date(d, year=True) for d in days}  # resolved now, not inside format_func
            as_of = st.selectbox(tr("as_of"), list(reversed(days)), index=0, label_visibility="collapsed",
                                 format_func=labels.get, key="today_day")
    with b:
        latest = signals["as_of"].max() if not signals.empty else None
        note = (f"{tr('last_data')} <b>{theme.esc(fmt_date(latest, year=True)) if latest else '–'}</b>"
                f"&nbsp;&nbsp;&nbsp;{tr('next_run')} <b>{theme.esc(fmt_run(data.next_run(pd.Timestamp.now(tz='UTC').to_pydatetime())))}</b>")
        st.markdown(f'<div class="hero-note" style="text-align:right">{note}</div>', unsafe_allow_html=True)

    if as_of is not None:
        day = signals[signals["as_of"] == as_of]
        lead = data.lead_signal(day)
        for r in lead.itertuples():
            meta = r.meta if isinstance(getattr(r, "meta", None), dict) else {}
            act, why = actions.decide(r.source, float(r.prob_up), float(r.confidence), meta.get("votes"))
            rows.append({"ticker": r.ticker, "source": r.source, "prob": float(r.prob_up), "direction": r.direction,
                         "action": act, "why": why, "mine": False})
    for tk in [w for w in watch if w not in {x["ticker"] for x in rows}]:
        d = my_runs.get(tk)
        if d is not None:
            sg = d["signal"]
            act, why = actions.decide("council", sg["prob_up"], sg["confidence"], sg["meta"].get("votes"))
            rows.append({"ticker": tk, "source": "council", "prob": float(sg["prob_up"]),
                         "direction": "up" if sg["prob_up"] >= 0.5 else "down", "action": act, "why": why,
                         "mine": d["finished_utc"]})
    by = {a_: sorted([x for x in rows if x["action"] == a_], key=lambda x: -abs(x["prob"] - 0.5)) for a_ in actions.ORDER}
    st.markdown(theme.board([(a_, actions.label(a_), actions.meaning(a_), [x["ticker"] for x in by[a_]])
                             for a_ in ["BUY", "HOLD", "WAIT", "SELL"]]), unsafe_allow_html=True)

# ---- my stocks: a slim line, opened only when you want to change it ----------------------------------------
ss["watch_sel"] = list(watch)
_all = c["frames"].signals
known = sorted(set(_all["ticker"])) if not _all.empty else []
label = (t("My stocks: ", "หุ้นที่ฉันสนใจ: ") + ", ".join(watch)) if watch else t(
    "My stocks: showing every stock. Pick up to 5 to follow.", "หุ้นที่ฉันสนใจ: ตอนนี้แสดงทุกตัว เลือกได้สูงสุด 5 ตัว")
with st.expander(label, icon=":material/star:", expanded=False):
    st.multiselect(t("Pick or type symbols", "เลือก หรือพิมพ์ชื่อย่อหุ้น"),
                   list(dict.fromkeys(known + picker.all_tickers() + watch)), key="watch_sel",
                   accept_new_options=True, on_change=_watch_changed, label_visibility="collapsed",
                   max_selections=cr.MAX_TICKERS, placeholder=t("e.g. NVDA, AAPL, PTT.BK", "เช่น NVDA, AAPL, PTT.BK"))
    group = st.segmented_control(
        t("Group", "กลุ่ม"), list(picker.STOCK_GROUPS), default=list(picker.STOCK_GROUPS)[0], key="watch_group",
        format_func=(picker.GROUP_TH.get if lang() == "th" else str), label_visibility="collapsed",
    ) or list(picker.STOCK_GROUPS)[0]
    with st.container(horizontal=True, gap="small"):
        for sym in picker.STOCK_GROUPS[group]:
            st.button(sym, key=f"w_{sym}", on_click=_watch_add, args=(sym,),
                      type="primary" if sym in watch else "secondary")
    if watch:
        from app.views.keys_panel import current as current_key
        key = current_key()
        busy = (j := runs.get(ss.get("job_id"))) is not None and j.state == "running"
        if st.button(t(f"Ask the AI council about {', '.join(watch)}", f"ให้ AI วิเคราะห์ {', '.join(watch)}"),
                     icon=":material/play_arrow:", type="primary", disabled=busy or not key["ready"], key="watch_run"):
            ss["picked"] = list(watch)
            ss["job_id"] = runs.start(key["provider"], key["model"], key["key"], list(watch), 1,
                                      base_url=key["base_url"])
            st.switch_page("views/council.py")
        if not key["ready"]:
            st.page_link("views/council.py", label=t("Put an API key on the Council page first",
                                                     "ใส่ API key ที่หน้า Council ก่อน"), icon=":material/key:")

no_signal = [w for w in watch if w not in {x["ticker"] for x in rows}]
if no_signal:
    with st.container(key="sheet_nosignal"):
        theme.rows([theme.row_html(tk, theme.esc(t("No signal yet. Ask the AI council about it.",
                                                   "ยังไม่มีสัญญาณ ลองให้ AI วิเคราะห์ตัวนี้")), "", "", None, "", "")
                    for tk in no_signal])

if not rows:
    st.info(t("No signals yet for these stocks. Ask the AI council on the Council page.",
              "ยังไม่มีสัญญาณของหุ้นเหล่านี้ ลองให้ AI วิเคราะห์ที่หน้า Council") if watch else tr("no_data"))
    st.stop()

table = data.today_table(signals, as_of).set_index("ticker") if as_of is not None else pd.DataFrame()

# ---- new version: trade plans (quant_5d meta["plan"]); hidden until that source has data for the day --------------
_all_sig = c.get("all_signals", signals)
if watch and not _all_sig.empty:
    _all_sig = _all_sig[_all_sig["ticker"].isin(watch)]
plans = plan.plans_for_day(_all_sig, as_of) if as_of is not None else pd.DataFrame()
if not plans.empty:
    with st.container(key="sheet_plans"):
        buys = plans[plans["is_buy"]]
        n_book = int(buys["in_book"].sum())
        theme.sheet_head(tr("plans_title"), (tr("sample_badge") + ", " if c["frames"].mode == "sample" else "")
                         + t(f"{n_book} of {len(buys)} buys go in the 10-stock book",
                             f"ซื้อ {len(buys)} ตัว เข้าพอร์ต 10 ตัว {n_book} ตัว"))
        cards = [plan.plan_card(r.ticker, float(r.prob_up), r.plan) for r in buys.itertuples()]
        if cards:
            st.markdown(plan.plan_cards(cards), unsafe_allow_html=True)
        else:
            st.caption(t("No buy today: nothing meets the entry rules.", "วันนี้ไม่มีตัวที่เข้าเงื่อนไขซื้อ"))
        rest = plans[~plans["is_buy"]]
        if not rest.empty:
            st.caption(tr("plans_no_buy") + ": " + ", ".join(rest["ticker"]))
        st.caption(tr("plans_hint"))


def row_item(x: dict) -> str:
    parts = []
    tk = x["ticker"]
    if not x["mine"] and tk in table.index:
        for s in ["council", "quant"]:
            if s != x["source"] and f"{s}_prob" in table.columns and pd.notna(table.at[tk, f"{s}_prob"]):
                d = table.at[tk, f"{s}_dir"]
                parts.append(f'{tr(s)} <span class="{d}">{arrow(d)} {table.at[tk, f"{s}_prob"]:.2f}</span>')
        if bool(table.at[tk, "disagree"]):
            parts.append(f'<span class="warn">⚠ {tr("disagree_tag")}</span>')
    src = t("my run ", "ที่ฉันรัน ") + str(x["mine"]) if x["mine"] else tr(x["source"])
    sub = f"<b>{theme.esc(actions.why(x['why']))}</b>, {theme.esc(src)}" + ("&nbsp;&nbsp;" + "&nbsp;&nbsp;".join(parts) if parts else "")
    return theme.row_html(tk, sub, actions.chip(x["action"], x["prob"]), x["action"], x["prob"],
                          bar_color(x["direction"]), f"{x['prob']:.0%}")


# ---- every stock, grouped by action; "wait" folded away -----------------------------------------------------
with st.container(key="sheet_today"):
    theme.sheet_head(tr("today_title"), t("strongest first in each group", "ในแต่ละกลุ่ม ตัวที่ชัดที่สุดอยู่บน"))
    FIRST = 6
    for a_ in ["BUY", "HOLD", "SELL"]:
        if by[a_]:
            st.markdown(theme.group_head(a_, actions.label(a_), len(by[a_]), actions.meaning(a_))
                        + "".join(row_item(x) for x in by[a_][:FIRST]), unsafe_allow_html=True)
            if len(by[a_]) > FIRST:
                with st.expander(t(f"{len(by[a_]) - FIRST} more", f"อีก {len(by[a_]) - FIRST} ตัว")):
                    theme.rows([row_item(x) for x in by[a_][FIRST:]])
    if by["WAIT"]:
        st.markdown(theme.group_head("WAIT", actions.label("WAIT"), len(by["WAIT"]), actions.meaning("WAIT")),
                    unsafe_allow_html=True)
        with st.expander(t(f"Show {len(by['WAIT'])} stocks to wait on", f"ดูหุ้นที่ให้รออีก {len(by['WAIT'])} ตัว")):
            theme.rows([row_item(x) for x in by["WAIT"]])
    scored = outcomes.groupby("source").size() if not outcomes.empty else pd.Series(dtype=int)
    min_scored = int(scored.reindex(c["sources"]).fillna(0).min()) if c["sources"] else 0
    st.caption(tr("not_advice") + " " + t(f"Scored so far: {min_scored} of the {MIN_N} needed before judging.",
                                          f"ปิดผลแล้ว {min_scored} จาก {MIN_N} ที่ต้องมีก่อนตัดสินว่าแม่นไหม"))

with st.container(key="sheet_chart"):
    theme.sheet_head(tr("price_chart"))
    a, b = st.columns([1, 2], vertical_alignment="bottom")
    tickers_now = [x["ticker"] for a_ in actions.ORDER for x in by[a_]]
    with a:
        ticker = st.selectbox(tr("ticker"), tickers_now)
    with b:
        show = st.segmented_control(tr("show_sources"), c["sources"], default=["combined"]
                                    if "combined" in c["sources"] else c["sources"][:1],
                                    selection_mode="multi", format_func={s: tr(s) for s in c["sources"]}.get)
    price_chart(ticker, signals, show or [])

"""Today: which source you are looking at and how far it can be trusted, a board of what it says, the new version's
trade plans, then a sortable screener (price, day change, one-month line, signal, target, stop, sector, size) with a
detail panel for the chosen stock."""

from __future__ import annotations

import math

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from app import actions, picker, plan, prices, runs, status, theme
from app import council_run as cr
from app.i18n import lang, tr
from app.views.common import ctx, fmt_date, price_chart

ss = st.session_state

SECTOR_NAMES = {"XLK": ("Tech", "เทคโนโลยี"), "XLY": ("Consumer", "สินค้าฟุ่มเฟือย"), "XLC": ("Media", "สื่อสาร"),
                "XLF": ("Finance", "การเงิน"), "XLV": ("Health", "สุขภาพ"), "XLE": ("Energy", "พลังงาน"),
                "XLP": ("Staples", "สินค้าจำเป็น"), "XLB": ("Materials", "วัสดุ"), "XLI": ("Industrials", "อุตสาหกรรม")}
SOURCE_PREF = ["quant_5d", "combined_v2", "quant", "combined", "council"]  # default view: first one with data


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def sector_of(tk: str) -> str:
    try:
        from trading_sim.v2.universe import SECTOR_ETF
        etf = SECTOR_ETF.get(tk)
    except Exception:
        etf = None
    pair = SECTOR_NAMES.get(etf or "")
    return t(*pair) if pair else "–"


def cap_of(tk: str) -> str:
    try:
        from trading_sim.v2.universe import LARGE_30, MID_40
    except Exception:
        return "–"
    if tk in LARGE_30:
        return t("Large", "ใหญ่")
    if tk in MID_40:
        return t("Mid", "กลาง")
    return "–"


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
frames = c["frames"]
watch = list(ss.get("watch") or [])
allsig = c.get("all_signals", c["signals"])
allsig = allsig[allsig["source"].isin(SOURCE_PREF)] if not allsig.empty else allsig
if watch and not allsig.empty:
    allsig = allsig[allsig["ticker"].isin(watch)]
stat = status.statuses(frames.outcomes)

# ---- how to read the page: one line, opened only when wanted ------------------------------------------------
st.markdown('<details class="welcome"><summary>' + theme.esc(t(
    "A paper-trading research desk, not investment advice. How to read this page",
    "โต๊ะวิจัยการเทรดจำลอง ไม่ใช่คำแนะนำการลงทุน · วิธีอ่านหน้านี้")) + "</summary>"
    + "".join(f"<p>{theme.esc(x)}</p>" for x in [
        t("Signals are recorded every weekday and scored 5 trading days later.",
          "ระบบบันทึกสัญญาณทุกวันทำการ แล้วตรวจผลอีก 5 วันทำการต่อมา"),
        t("Each source carries a trust label. Until one is Proven, treat its calls as an experiment.",
          "แต่ละแหล่งสัญญาณมีป้ายบอกความน่าเชื่อถือ ถ้ายังไม่ได้ป้าย 'พิสูจน์แล้ว' ให้มองเป็นการทดลอง"),
        t("Tap a stock in the table for its chart, target and stop. Star up to 5 stocks to follow them on every page.",
          "แตะหุ้นในตารางเพื่อดูกราฟ เป้า และ stop ติดดาวหุ้นได้สูงสุด 5 ตัว เพื่อให้ทุกหน้าโชว์เฉพาะตัวนั้น"),
    ]) + "</details>", unsafe_allow_html=True)


# ---- my stocks: a slim line, opened only when you want to change it ----------------------------------------
def my_stocks() -> None:
    ss["watch_sel"] = list(watch)
    known = sorted(set(frames.signals["ticker"])) if not frames.signals.empty else []
    label = (t("My stocks: ", "หุ้นที่ติดดาว: ") + ", ".join(watch)) if watch else t(
        "My stocks: showing every stock. Star up to 5 to follow.", "หุ้นที่ติดดาว: ตอนนี้แสดงทุกตัว ติดดาวได้สูงสุด 5 ตัว")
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


if allsig.empty:
    my_stocks()
    st.info(t("No signals yet for these stocks. Ask the AI council on the Council page.",
              "ยังไม่มีสัญญาณของหุ้นเหล่านี้ ลองให้ AI วิเคราะห์ที่หน้า Council") if watch else tr("no_data"))
    st.stop()

days = sorted(allsig["as_of"].unique())
have = [s for s in SOURCE_PREF if s in set(allsig["source"])]

# ---- the board: one source at a time, with its trust label ------------------------------------------------------
with st.container(key="hero_today"):
    a, b = st.columns([1, 2], vertical_alignment="center")
    with a:
        labels = {d: fmt_date(d, year=True) for d in days}
        as_of = st.selectbox(tr("as_of"), list(reversed(days)), index=0, label_visibility="collapsed",
                             format_func=labels.get, key="today_day")
    day_all = allsig[allsig["as_of"] == as_of]
    have_day = [s for s in have if s in set(day_all["source"])] or have
    with b:
        src = st.segmented_control(t("Signal source", "แหล่งสัญญาณ"), have_day, default=have_day[0],
                                   key="today_src", format_func=lambda s: tr(s), label_visibility="collapsed") \
            or have_day[0]
    day = day_all[day_all["source"] == src]
    code_of = {}
    for r in day.itertuples():
        meta = r.meta if isinstance(r.meta, dict) else {}
        code_of[r.ticker] = actions.classify(src, float(r.prob_up), float(r.confidence), meta.get("votes"), meta)
    st.markdown(f'<div class="srcline"><span class="sn">{theme.esc(tr(src))}</span>'
                f'{status.badge_html(src, stat.get(src))}'
                f'<span class="sx">{theme.esc(status.note(src))}</span></div>', unsafe_allow_html=True)
    vocab = actions.VOCAB[actions.vocab_of(src)]
    probs = dict(zip(day["ticker"], day["prob_up"]))
    cols = []
    for code in vocab:
        tks = sorted([tk for tk, cd in code_of.items() if cd == code], key=lambda x: -abs(probs.get(x, 0.5) - 0.5))
        cols.append((actions.kind(code), actions.label(code), actions.meaning(code), tks))
    st.markdown(theme.board(cols, arrows=[actions.arrow(cd) for cd in vocab]), unsafe_allow_html=True)
    if stat.get(src) != "proven":
        st.markdown('<div class="hero-note">' + theme.esc(t(
            "This source has not proven an edge yet: read these as a record of what it says, not as advice.",
            "แหล่งนี้ยังไม่ได้พิสูจน์ว่ามี edge ให้อ่านเป็นบันทึกว่ามันพูดอะไร ไม่ใช่คำแนะนำ")) + "</div>",
            unsafe_allow_html=True)

my_stocks()

no_signal = [w for w in watch if w not in set(day_all["ticker"])]
if no_signal:
    with st.container(key="sheet_nosignal"):
        theme.rows([theme.row_html(tk, theme.esc(t("No signal yet. Ask the AI council about it.",
                                                   "ยังไม่มีสัญญาณ ลองให้ AI วิเคราะห์ตัวนี้")), "", "", None, "", "")
                    for tk in no_signal])

# ---- prices for every stock on the board ------------------------------------------------------------------
tickers = sorted(set(day_all["ticker"]) | set(watch))
with st.spinner(t("Loading prices…", "กำลังโหลดราคา…")):
    snap = (prices.snapshot_from_frames(frames.prices, tickers) if frames.mode == "sample"
            else prices.snapshot(tickers)).set_index("ticker")

# plans of the day (quant_5d), used by alerts, the plan cards and the table's target / stop columns
plans = plan.plans_for_day(day_all, as_of)
plan_by = {r.ticker: r.plan for r in plans.itertuples()} if not plans.empty else {}

# ---- alerts: a starred stock reached its plan's first target or its stop -----------------------------------
if watch and plan_by and not snap.empty:
    for tk in watch:
        p_ = plan_by.get(tk)
        if p_ is None or p_.get("action") != "buy" or tk not in snap.index:
            continue
        px = float(snap.at[tk, "price"])
        if px >= float(p_["target_lo"]):
            st.markdown(f'<div class="alert up">↑ {theme.esc(tk)} ' + theme.esc(t(
                f"reached its first target {float(p_['target_lo']):,.2f} (last {px:,.2f})",
                f"แตะเป้าแรก {float(p_['target_lo']):,.2f} แล้ว (ล่าสุด {px:,.2f})")) + "</div>", unsafe_allow_html=True)
        elif px <= float(p_["stop"]):
            st.markdown(f'<div class="alert down">↓ {theme.esc(tk)} ' + theme.esc(t(
                f"fell to its stop {float(p_['stop']):,.2f} (last {px:,.2f})",
                f"หลุด stop {float(p_['stop']):,.2f} แล้ว (ล่าสุด {px:,.2f})")) + "</div>", unsafe_allow_html=True)

# ---- new version: trade plans ------------------------------------------------------------------------------
if not plans.empty and src == "quant_5d":
    with st.container(key="sheet_plans"):
        buys = plans[plans["is_buy"]]
        n_book = int(buys["in_book"].sum())
        theme.sheet_head(tr("plans_title"), (tr("sample_badge") + ", " if frames.mode == "sample" else "")
                         + t(f"{n_book} of {len(buys)} buys go in the 10-stock book",
                             f"ซื้อ {len(buys)} ตัว เข้าพอร์ต 10 ตัว {n_book} ตัว"))
        cards = [plan.plan_card(r.ticker, float(r.prob_up), r.plan) for r in buys.head(6).itertuples()]
        if cards:
            st.markdown(plan.plan_cards(cards), unsafe_allow_html=True)
            if len(buys) > 6:
                st.caption(t(f"{len(buys) - 6} more buys are in the table below.",
                             f"แผนซื้ออีก {len(buys) - 6} ตัวอยู่ในตารางด้านล่าง"))
        else:
            st.caption(t("No buy today: nothing meets the entry rules.", "วันนี้ไม่มีตัวที่เข้าเงื่อนไขซื้อ"))
        st.caption(tr("plans_hint"))

# ---- screener -----------------------------------------------------------------------------------------------
rows = []
for r in day.itertuples():
    meta = r.meta if isinstance(r.meta, dict) else {}
    code = code_of[r.ticker]
    p_ = plan_by.get(r.ticker) if src == "quant_5d" else None
    pr = snap.loc[r.ticker] if r.ticker in snap.index else None
    rows.append({
        "ticker": r.ticker,
        "price": None if pr is None else float(pr["price"]),
        "change": None if pr is None or pr["change"] is None or (isinstance(pr["change"], float) and math.isnan(pr["change"]))
        else float(pr["change"]) * 100,
        "spark": [] if pr is None else list(pr["spark"]),
        "signal": actions.chip(code),
        "prob": float(r.prob_up) * 100,
        "target": None if not p_ else f"{float(p_['target_lo']):,.2f}–{float(p_['target_hi']):,.2f}",
        "stop": None if not p_ else float(p_["stop"]),
        "sector": sector_of(r.ticker),
        "cap": cap_of(r.ticker),
        "_code": code,
        "_rank": vocab.index(code) if code in vocab else 99,
    })
table = pd.DataFrame(rows)
if not table.empty:
    table = table.sort_values(["_rank", "prob"], ascending=[True, False]).reset_index(drop=True)

with st.container(key="sheet_screener"):
    theme.sheet_head(t("All stocks", "หุ้นทั้งหมด"), t(f"{len(table)} stocks, prices as of ",
                                                       f"{len(table)} ตัว ราคา ณ ")
                     + (fmt_date(max(snap["price_date"]), year=True) if not snap.empty else "–"))
    caps = sorted(set(table["cap"]) - {"–"}) if not table.empty else []
    f1, f2, f3 = st.columns([1, 1, 1] if len(caps) > 1 else [1, 1, 0.01])
    with f1:
        secs = sorted(set(table["sector"]) - {"–"}) if not table.empty else []
        pick_sec = st.multiselect(t("Sector", "กลุ่มธุรกิจ"), secs, key="scr_sec", placeholder=t("All sectors", "ทุกกลุ่ม"))
    with f2:
        sigs = [actions.chip(cd) for cd in vocab]
        pick_sig = st.multiselect(t("Signal", "สัญญาณ"), sigs, key="scr_sig", placeholder=t("All signals", "ทุกสัญญาณ"))
    with f3:
        pick_cap = st.segmented_control(t("Size", "ขนาด"), caps, selection_mode="multi", key="scr_cap") \
            if len(caps) > 1 else []
    view = table
    if pick_cap:
        view = view[view["cap"].isin(pick_cap)]
    if pick_sec:
        view = view[view["sector"].isin(pick_sec)]
    if pick_sig:
        view = view[view["signal"].isin(pick_sig)]
    show_plan_cols = src == "quant_5d"
    cfg = {
        "ticker": st.column_config.TextColumn(t("Stock", "หุ้น"), width="small", pinned=True),
        "price": st.column_config.NumberColumn(t("Price", "ราคา"), format="%.2f"),
        "change": st.column_config.NumberColumn(t("Day %", "วันนี้ %"), format="%+.2f%%"),
        "spark": st.column_config.LineChartColumn(t("1 month", "1 เดือน"), width="small"),
        "signal": st.column_config.TextColumn(t("Signal", "สัญญาณ")),
        "prob": st.column_config.ProgressColumn(t("Chance up", "โอกาสขึ้น"), format="%.0f%%", min_value=0,
                                                max_value=100, width="small"),
        "target": st.column_config.TextColumn(t("Target", "เป้า")),
        "stop": st.column_config.NumberColumn("Stop", format="%.2f"),
        "sector": st.column_config.TextColumn(t("Sector", "กลุ่มธุรกิจ")),
        "cap": st.column_config.TextColumn(t("Size", "ขนาด"), width="small"),
    }
    # the signal sits next to the name, so a phone shows it without scrolling sideways
    order = ["ticker", "signal", "prob"] + (["target", "stop"] if show_plan_cols else []) \
        + ["price", "change", "spark", "sector", "cap"]
    left, right = st.columns([1.55, 1], gap="medium")
    with left:
        ev = st.dataframe(view[order] if not view.empty else pd.DataFrame(columns=order), column_config=cfg,
                          hide_index=True, width="stretch", on_select="rerun", selection_mode="single-cell",
                          key="scr_table", height=min(36 * (len(view) + 1) + 4, 620))
        st.caption(t("Tap any cell of a stock for details. Tap a column title to sort.",
                     "แตะช่องไหนก็ได้ของหุ้นเพื่อดูรายละเอียด แตะหัวคอลัมน์เพื่อเรียง") + " " + tr("not_advice"))
    sel = getattr(ev, "selection", None) if ev is not None else None
    cells = (sel.get("cells") if isinstance(sel, dict) else getattr(sel, "cells", None)) or []
    sel_rows = [c[0] for c in cells]
    chosen = view.iloc[sel_rows[0]]["ticker"] if sel_rows and sel_rows[0] < len(view) else (
        view.iloc[0]["ticker"] if not view.empty else None)
    picked_now = bool(sel_rows) and ss.get("scr_prev") != chosen
    ss["scr_prev"] = chosen if sel_rows else None
    if picked_now:
        # on a phone the panel sits under the table: bring it into view so the tap visibly does something
        components.html("<script>/*" + theme.esc(str(chosen)) + "*/ const d = window.parent.document;"
                        " if (window.parent.innerWidth < 768) { const a = d.querySelector('.st-key-scr_detail');"
                        " if (a) a.scrollIntoView({behavior: 'smooth', block: 'start'}); }</script>", height=0)

    with right, st.container(key="scr_detail"):
        if chosen is None:
            st.caption(t("No stock matches the filters.", "ไม่มีหุ้นตรงกับตัวกรอง"))
        else:
            code = code_of.get(chosen, "")
            pr = snap.loc[chosen] if chosen in snap.index else None
            ch = None if pr is None else pr["change"]
            ch_txt = "" if ch is None or (isinstance(ch, float) and math.isnan(ch)) else (
                f'<span class="{"up" if ch >= 0 else "down"}">{"↑" if ch >= 0 else "↓"} {ch * 100:+.2f}%</span>')
            px_txt = "" if pr is None else f"{float(pr['price']):,.2f}"
            st.markdown(f'<div class="sheet-head"><span class="sheet-title">{theme.esc(chosen)}</span>'
                        f'<span class="sheet-aside">{px_txt} {ch_txt}</span></div>'
                        f'<div class="row-sub">{theme.esc(sector_of(chosen))}, {theme.esc(cap_of(chosen))}</div>',
                        unsafe_allow_html=True)
            p_ = plan_by.get(chosen)
            lines = []
            if p_ is not None:
                pal = theme.pal()
                lines = [{"price": p_["entry"], "color": pal.INK, "title": t("entry", "เข้า"), "style": 0},
                         {"price": p_["target_lo"], "color": pal.FOREST, "title": "P50"},
                         {"price": p_["target_hi"], "color": pal.FOREST, "title": "P75"},
                         {"price": p_["stop"], "color": pal.OXBLOOD, "title": "stop"}]
            price_chart(chosen, day_all, [], key="scr_chart", price_lines=lines, height=360, default="1D")
            if p_ is not None:
                st.markdown(plan.plan_card(chosen, float(probs.get(chosen, 0.5)), p_), unsafe_allow_html=True)
                why_ = p_.get("reasons") or []
                if why_:
                    st.caption(t("Why: ", "เหตุผล: ") + ", ".join(str(x) for x in why_))
            # every source's view of this stock, each with its trust label
            items = []
            for s_ in have:
                rr = day_all[(day_all["source"] == s_) & (day_all["ticker"] == chosen)]
                if rr.empty:
                    continue
                r0 = rr.iloc[0]
                m0 = r0["meta"] if isinstance(r0["meta"], dict) else {}
                cd = actions.classify(s_, float(r0["prob_up"]), float(r0["confidence"]), m0.get("votes"), m0)
                items.append(f'<div class="srcview"><span class="sn">{theme.esc(tr(s_))}</span>'
                             f'{status.badge_html(s_, stat.get(s_))}<span class="sp"></span>'
                             f'<span class="chip {actions.kind(cd)}">{theme.esc(actions.chip(cd, float(r0["prob_up"])))}</span></div>')
            if items:
                st.markdown('<div class="row-sub" style="margin-top:0.6rem">' + theme.esc(
                    t("What each source says", "แต่ละแหล่งว่าอย่างไร")) + "</div>", unsafe_allow_html=True)
                st.markdown('<div class="srcviews">' + "".join(items) + "</div>", unsafe_allow_html=True)

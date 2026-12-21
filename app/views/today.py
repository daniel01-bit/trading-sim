"""Today: which source you are looking at and how far it can be trusted, a board of what it says, the new version's
trade plans, then a sortable screener (price, day change, one-month line, signal, target, stop, sector, size) with a
detail panel for the chosen stock."""

from __future__ import annotations

import math

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from app import actions, decide, picker, plan, prices, runs, status, theme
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


def spark_svg(values, up: bool) -> str:
    """A one-month line, 84 by 26, coloured by the month's direction."""
    v = [float(x) for x in values if x is not None and not (isinstance(x, float) and math.isnan(x))]
    if len(v) < 2:
        return ""
    lo, hi = min(v), max(v)
    span = (hi - lo) or 1.0
    pts = " ".join(f"{i * 84 / (len(v) - 1):.1f},{24 - (x - lo) / span * 22:.1f}" for i, x in enumerate(v))
    return (f'<svg class="spark {"up" if up else "down"}" viewBox="0 0 84 26" width="84" height="26" aria-hidden="true">'
            f'<polyline points="{pts}" fill="none" stroke-width="1.6" stroke-linejoin="round" '
            f'stroke-linecap="round"/></svg>')


def screener_row(r, selected: bool, plan_cols: bool) -> str:
    """One stock as a row: name and sector, signal chip, chance bar, (target / stop), price and day change, line."""
    kind = actions.kind(r.code)
    chg = r.change
    has_chg = chg is not None and not (isinstance(chg, float) and math.isnan(chg))
    chg_html = (f'<span class="chg {"up" if chg >= 0 else "down"}">{"↑" if chg >= 0 else "↓"} {abs(chg):.2f}%</span>'
                if has_chg else '<span class="chg">–</span>')
    price = "–" if r.price is None or (isinstance(r.price, float) and math.isnan(r.price)) else f"{r.price:,.2f}"
    spark = list(r.spark) if isinstance(r.spark, (list, tuple)) else []
    month_up = len(spark) > 1 and spark[-1] >= spark[0]
    plan_html = ""
    if plan_cols:
        plan_html = (f'<span class="tgt hide-s">{theme.esc(r.target)}<small>stop {r.stop:,.2f}</small></span>'
                     if r.target else '<span class="tgt hide-s">–</span>')
    return (f'<div class="srow{" sel" if selected else ""}{" plan" if plan_cols else ""}">'
            f'<span class="nm"><b>{theme.esc(r.ticker)}</b><small>{theme.esc(r.sector)}</small></span>'
            f'<span><span class="chip {kind}" title="{theme.esc(actions.label(r.code))}">'
            f'{theme.esc(actions.short_chip(r.code))}</span></span>'
            f'<span class="pb"><span class="bar"><i style="width:{max(0.0, min(100.0, r.prob)):.0f}%"></i></span>'
            f'<span class="pv">{r.prob:.0f}%</span></span>'
            f'{plan_html}'
            f'<span class="num"><b>{price}</b>{chg_html}</span>'
            f'<span class="hide-s">{spark_svg(spark, month_up)}</span></div>')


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
    cols, counts = [], {}
    for code in vocab:
        tks = sorted([tk for tk, cd in code_of.items() if cd == code], key=lambda x: -abs(probs.get(x, 0.5) - 0.5))
        counts[code] = tks
        cols.append((actions.kind(code), actions.label(code), actions.meaning(code), tks))
    # one sentence first: what the board asks you to do today
    st.markdown('<div class="todo"><span class="tl">' + theme.esc(t("Today", "วันนี้")) + "</span>"
                + theme.esc(decide.today_line(actions.vocab_of(src), counts, stat.get(src) == "proven"))
                + "</div>", unsafe_allow_html=True)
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

def decision_box(tk: str, p_: dict) -> None:
    """Before-you-buy checklist and what a chosen amount would make or lose, for one plan."""
    agree = others = 0
    for s_ in have:
        if s_ == plan.PLAN_SOURCE:
            continue
        rr = day_all[(day_all["source"] == s_) & (day_all["ticker"] == tk)]
        if rr.empty:
            continue
        others += 1
        agree += int(float(rr.iloc[0]["prob_up"]) > 0.5)
    checks = decide.checklist(p_, stat.get(plan.PLAN_SOURCE) == "proven", agree, others)
    passed = sum(1 for ok, _ in checks if ok)
    total = sum(1 for ok, _ in checks if ok is not None)
    items = "".join(f'<li class="{"ok" if ok else ("na" if ok is None else "no")}">'
                    f'<span class="ck">{"✓" if ok else ("–" if ok is None else "✗")}</span>{theme.esc(txt)}</li>'
                    for ok, txt in checks)
    st.markdown(f'<div class="decide"><div class="dh"><span>{theme.esc(t("Before you buy", "ก่อนตัดสินใจซื้อ"))}</span>'
                f'<span class="dn">{passed}/{total}</span></div><ul class="checklist">{items}</ul></div>',
                unsafe_allow_html=True)
    amt = st.number_input(t("If I put in (baht)", "ถ้าลงเงิน (บาท)"), min_value=1000, max_value=10_000_000,
                          value=int(ss.get("dec_amt", 10_000)), step=1000, key=f"dec_amt_{tk}")
    ss["dec_amt"] = amt
    m = decide.money(p_, float(amt))
    st.markdown('<div class="stats money">' + "".join([
        theme.stat(t("At the stop", "ถ้าโดน stop"), f"{m['stop']:+,.0f}", t("most the plan risks", "เสียมากสุดตามแผน"),
                   "down"),
        theme.stat(t("At P50", "ถึงเป้า P50"), f"{m['p50']:+,.0f}", t("half of past buys", "ครึ่งหนึ่งในอดีตถึง"), "up"),
        theme.stat(t("At P75", "ถึงเป้า P75"), f"{m['p75']:+,.0f}", t("a quarter of them", "หนึ่งในสี่ถึง"), "up"),
    ]) + "</div>", unsafe_allow_html=True)
    st.caption(t("In baht, before costs and slippage. A paper-trading aid, not advice.",
                 "หน่วยเป็นบาท ยังไม่หักค่าธรรมเนียมและส่วนต่างราคา ใช้ช่วยคิดสำหรับเทรดจำลอง ไม่ใช่คำแนะนำ"))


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
        "code": code,
        "rank": vocab.index(code) if code in vocab else 99,
    })
table = pd.DataFrame(rows)
if not table.empty:
    table = table.sort_values(["rank", "prob"], ascending=[True, False]).reset_index(drop=True)

with st.container(key="sheet_screener"):
    theme.sheet_head(t("All stocks", "หุ้นทั้งหมด"), t(f"{len(table)} stocks, prices as of ",
                                                       f"{len(table)} ตัว ราคา ณ ")
                     + (fmt_date(max(snap["price_date"]), year=True) if not snap.empty else "–"))
    # filters: one row of signal pills (with counts) and a sort; sector and size live in a small popover
    counts = table["code"].value_counts().to_dict() if not table.empty else {}
    sig_opts = ["ALL"] + [cd for cd in vocab if counts.get(cd)]
    f1, f2, f3 = st.columns([3, 1, 0.8], vertical_alignment="center")
    with f1:
        pick_sig = st.pills(t("Signal", "สัญญาณ"), sig_opts, default="ALL", key="scr_sig1", label_visibility="collapsed",
                            format_func={cd: (t(f"All {len(table)}", f"ทั้งหมด {len(table)}") if cd == "ALL"
                                              else f"{actions.chip(cd)} {counts.get(cd, 0)}") for cd in sig_opts}.get) \
            or "ALL"
    with f2:
        sorts = {"signal": t("Signal", "สัญญาณ"), "prob": t("Chance up", "โอกาสขึ้น"),
                 "change": t("Day %", "วันนี้ %"), "ticker": t("Name", "ชื่อ")}
        sort_by = st.selectbox(t("Sort by", "เรียงตาม"), list(sorts), key="scr_sort", label_visibility="collapsed",
                               format_func={k: t("Sort: ", "เรียง: ") + v for k, v in sorts.items()}.get)
    with f3:
        caps = sorted(set(table["cap"]) - {"–"}) if not table.empty else []
        secs = sorted(set(table["sector"]) - {"–"}) if not table.empty else []
        n_on = len(ss.get("scr_sec") or []) + len(ss.get("scr_cap") or [])
        with st.popover(t("Filter", "กรอง") + (f" · {n_on}" if n_on else ""), icon=":material/tune:", width="stretch"):
            pick_sec = st.multiselect(t("Sector", "กลุ่มธุรกิจ"), secs, key="scr_sec",
                                      placeholder=t("All sectors", "ทุกกลุ่ม"))
            pick_cap = st.segmented_control(t("Size", "ขนาด"), caps, selection_mode="multi", key="scr_cap") \
                if len(caps) > 1 else []
    view = table
    if pick_sig != "ALL":
        view = view[view["code"] == pick_sig]
    if pick_cap:
        view = view[view["cap"].isin(pick_cap)]
    if pick_sec:
        view = view[view["sector"].isin(pick_sec)]
    if sort_by == "prob":
        view = view.sort_values("prob", ascending=False)
    elif sort_by == "change":
        view = view.sort_values("change", ascending=False, na_position="last")
    elif sort_by == "ticker":
        view = view.sort_values("ticker")
    show_plan_cols = src == "quant_5d"
    tickers_in_view = list(view["ticker"]) if not view.empty else []
    if ss.get("scr_pick") not in tickers_in_view:
        ss["scr_pick"] = tickers_in_view[0] if tickers_in_view else None
    chosen = ss.get("scr_pick")

    def _pick(tk: str) -> None:
        ss["scr_pick"] = tk
        ss["scr_scroll"] = True

    left, right = st.columns([1.35, 1], gap="medium")
    with left:
        head = (f'<div class="srow head{" plan" if show_plan_cols else ""}"><span>{t("Stock", "หุ้น")}</span>'
                f'<span>{t("Signal", "สัญญาณ")}</span><span>{t("Chance", "โอกาส")}</span>'
                + (f'<span class="hide-s">{t("Target / stop", "เป้า / stop")}</span>' if show_plan_cols else "")
                + f'<span class="num">{t("Price", "ราคา")}</span><span class="hide-s">{t("1 month", "1 เดือน")}</span></div>')
        st.markdown(head, unsafe_allow_html=True)
        with st.container(key="scr_rows", height=600 if len(view) > 9 else "content", border=False):
            if view.empty:
                st.markdown('<div class="empty">' + theme.esc(t("No stock matches these filters.",
                                                               "ไม่มีหุ้นตรงกับตัวกรองนี้")) + "</div>",
                            unsafe_allow_html=True)
            for r in view.itertuples():
                with st.container(key=f"srow_{r.ticker}"):
                    st.markdown(screener_row(r, r.ticker == chosen, show_plan_cols), unsafe_allow_html=True)
                    st.button(r.ticker, key=f"srow_btn_{r.ticker}", on_click=_pick, args=(r.ticker,))
        st.caption(t("Tap a stock for its chart, target and stop. ", "แตะหุ้นเพื่อดูกราฟ เป้า และ stop ")
                   + tr("not_advice"))
    if ss.pop("scr_scroll", False):
        # on a phone the panel sits under the list: bring it into view so the tap visibly does something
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
                if p_.get("action") == "buy":
                    decision_box(chosen, p_)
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

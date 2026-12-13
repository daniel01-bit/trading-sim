"""Council: run the LLM council on chosen stocks (keeps running if you switch pages), see a clear
BUY / HOLD / SELL / WAIT for each, then browse the official daily council results from the ledger."""

from __future__ import annotations

import streamlit as st

from app import council_run as cr
from app import actions, picker, runs, theme
from app.translate import council_texts, prefetch, th
from app.i18n import lang, tr
from app.views.common import bar_color, ctx, fmt_date, price_chart
from app.views.keys_panel import api_key_panel, current as current_key

ss = st.session_state


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def card_for(ticker: str, prob: float, conf: float, votes: list | None, meta_line: str) -> str:
    action, why = actions.decide("council", prob, conf, votes)
    return theme.action_card(ticker, action, actions.label(action), actions.why(why), meta_line)


def run_card(doc: dict) -> str:
    if not doc.get("ok"):
        return theme.action_card(doc.get("ticker", "?"), t("Failed", "ล้มเหลว"), "", doc.get("error", "")[:160])
    sig = doc["signal"]
    u = doc.get("usage") or {}
    tok = int(u.get("prompt_tokens", 0)) + int(u.get("output_tokens", 0))
    meta = f"prob {sig['prob_up']:.2f} · conf {sig['confidence']:.2f}" + (f" · {tok:,} tokens" if tok else "")
    return card_for(doc["ticker"], sig["prob_up"], sig["confidence"], sig["meta"].get("votes"), meta)


def add_ticker(sym: str) -> None:
    sel = list(ss.get("picked") or [])
    if sym not in sel and len(sel) < cr.MAX_TICKERS:
        ss["picked"] = sel + [sym]


# ---- 0. latest scored daily council, always visible -----------------------------------------------------
_c0 = ctx()
_daily = _c0["signals"][_c0["signals"]["source"] == "council"] if not _c0["signals"].empty else _c0["signals"]
if not _daily.empty:
    _last = _daily["as_of"].max()
    with st.container(key="sheet_latest_council"):
        theme.sheet_head(t("Latest daily council", "Council รอบล่าสุด"), fmt_date(_last, year=True))
        _cards = []
        for r in _daily[_daily["as_of"] == _last].sort_values("prob_up", ascending=False).itertuples():
            _m = r.meta if isinstance(r.meta, dict) else {}
            _cards.append(card_for(r.ticker, float(r.prob_up), float(r.confidence), _m.get("votes"),
                                   f"prob {r.prob_up:.2f}, conf {r.confidence:.2f}"))
        theme.action_cards(_cards)
        st.caption(t("Votes, headlines and the debate are under Daily council below.",
                     "ดูโหวต ข่าว และสรุปการดีเบตได้ที่ส่วน Council รอบรายวัน ด้านล่าง"))

# ---- 1. run the council ---------------------------------------------------------------------
with st.container(key="sheet_run"):
    theme.sheet_head(t("Ask the council", "ให้ AI วิเคราะห์หุ้น"),
                     t("up to 5 stocks · keeps running if you switch pages", "สูงสุด 5 ตัว · สลับหน้าได้ ไม่หยุดรัน"))
    # "picked" survives page switches; the widget key is refilled from it on every run
    ss.setdefault("picked", list(ss.get("watch") or []) or ["NVDA"])
    ss["run_sel"] = list(ss["picked"])
    options = list(dict.fromkeys(picker.all_tickers() + list(ss["picked"])))
    st.multiselect(t("Stocks to analyse (pick or type a symbol)", "หุ้นที่จะวิเคราะห์ (เลือก หรือพิมพ์ชื่อย่อเอง)"),
                   options, key="run_sel", max_selections=cr.MAX_TICKERS, accept_new_options=True,
                   placeholder="NVDA, AAPL, PTT.BK …",
                   on_change=lambda: ss.update(picked=list(ss["run_sel"])))
    with st.expander(t("Help me pick", "ตัวช่วยเลือกหุ้น"), icon=":material/lightbulb:"):
        tab_groups, tab_hot = st.tabs([t("By group", "ตามกลุ่ม"), t("Hot this week", "ขยับแรงสัปดาห์นี้")])
        with tab_groups:
            group = st.segmented_control(
                t("Group", "กลุ่ม"), list(picker.STOCK_GROUPS), default=list(picker.STOCK_GROUPS)[0], key="pick_group",
                format_func=(picker.GROUP_TH.get if lang() == "th" else str), label_visibility="collapsed",
            ) or list(picker.STOCK_GROUPS)[0]
            with st.container(horizontal=True, gap="small"):
                for sym in picker.STOCK_GROUPS[group]:
                    st.button(sym, key=f"pick_{sym}", on_click=add_ticker, args=(sym,),
                              type="primary" if sym in ss["picked"] else "secondary")
        with tab_hot:
            st.caption(t("Ranks the stocks in all groups by how much they moved in 7 days (no indicators). "
                         "Big moves give the council more to debate.",
                         "เรียงหุ้นทุกกลุ่มตามขนาดการขยับของราคาใน 7 วัน (ไม่ใช้ indicator) หุ้นที่ขยับแรงมักมีข่าวให้ council ถกกันเยอะ"))
            if st.button(t("Scan 7-day movers", "สแกนหุ้นที่ขยับแรง 7 วัน"), icon=":material/radar:", key="scan_hot"):
                with st.spinner(t("Scanning…", "กำลังสแกน…")):
                    ss["hot_rows"] = picker.hot_7d(tuple(picker.all_tickers()))
                if not ss["hot_rows"]:
                    st.caption(t("Could not load prices right now.", "โหลดราคาไม่ได้ในตอนนี้"))
            with st.container(horizontal=True, gap="small"):
                for sym, move in ss.get("hot_rows", []):
                    st.button(f"{picker.heat(move)} {sym} {move:+.1f}%", key=f"hot_{sym}", on_click=add_ticker,
                              args=(sym,), type="primary" if sym in ss["picked"] else "secondary")

    key = current_key()
    job = runs.get(ss.get("job_id"))
    busy = job is not None and job.state == "running"
    a, b = st.columns([3, 1], vertical_alignment="bottom")
    with b:
        rounds = st.number_input(t("Debate rounds", "รอบดีเบต"), min_value=1, max_value=3, value=1, key="run_rounds")
    tickers = cr.parse_tickers(",".join(ss.get("picked") or []))
    with a:
        go = st.button(t("Run council", "รัน Council") + (f" ({len(tickers)})" if tickers else ""), type="primary",
                       icon=":material/play_arrow:", width="stretch", key="run_go",
                       disabled=busy or not tickers or not key["ready"])
    api_key_panel()
    if go and tickers and key["ready"] and not busy:
        ss["job_id"] = runs.start(key["provider"], key["model"], key["key"], tickers, int(rounds),
                                  base_url=key["base_url"])
        st.rerun()


@st.fragment(run_every=2)
def job_status() -> None:
    job = runs.get(ss.get("job_id"))
    if job is None:
        return
    if job.state == "running":
        n = len(job.tickers)
        st.progress(job.done / n if n else 0.0,
                    text=t(f"Council is meeting on {job.current or '…'} ({job.done}/{n} done)",
                           f"Council กำลังวิเคราะห์ {job.current or '…'} (เสร็จแล้ว {job.done}/{n})"))
        if job.lines:
            st.caption(" · ".join(job.lines[-1].split(" · ")[1:]))
        return
    if ss.get("job_shown") != job.id:  # finished while we were polling: redraw the page once
        ss["job_shown"] = job.id
        st.rerun(scope="app")


job_status()

job = runs.get(ss.get("job_id"))
if job is not None and job.state != "running":
    docs = [d for d in runs.list_runs() if d.get("id") in set(job.run_ids)]
    prefetch([x for d in docs if d.get("ok") for x in council_texts(d["signal"]["meta"])])
    with st.container(key="sheet_result"):
        theme.sheet_head(t("What to do", "ควรทำอะไร"), f"{job.started_utc} · {job.provider}")
        if job.error:
            st.error(job.error)
        theme.action_cards([run_card(d) for d in sorted(docs, key=lambda d: d.get("ticker", ""))])
        st.caption(tr("not_advice") + " " + t("These runs are saved in History and are not scored.",
                                              "ผลรอบนี้บันทึกไว้ในหน้า ประวัติ และไม่ถูกนับคะแนน"))
        for d in docs:
            if not d.get("ok"):
                continue
            meta = d["signal"]["meta"]
            with st.expander(f"{d['ticker']} · " + t("votes, headlines and summary", "โหวต ข่าว และสรุป")):
                for v in meta.get("votes", []):
                    st.markdown(f"**{v['persona']}** · {tr(v['vote'])} · {v['prob_up']:.2f}  \n{th(v['reason'])}")
                if meta.get("summary"):
                    st.markdown("**" + tr("summary") + "**  \n" + th(meta["summary"]))
                if meta.get("headlines"):
                    st.markdown("**" + tr("headlines") + "**\n\n" + "\n".join(f"- {th(h)}" for h in meta["headlines"]))

def _persona_short(name: str) -> str:
    """Short bar-chart label: drop leading 'The ' so real personas don't all become 'The'."""
    parts = [w for w in str(name or "?").split() if w]
    if len(parts) > 1 and parts[0].lower() == "the":
        parts = parts[1:]
    return parts[0] if parts else "?"


# ---- 2. official daily council (ledger) -----------------------------------------------------
c = ctx()
allsig = c["signals"]
sig = allsig[allsig["source"] == "council"]
show_daily = bool(ss.get("show_daily_council", False))
h_title, h_btn = st.columns([4, 1], vertical_alignment="center")
with h_title:
    st.subheader(t("Daily council (scored)", "Council รอบรายวัน (นับคะแนน)"))
with h_btn:
    lbl = t("Hide", "ซ่อน") if show_daily else t("Show", "แสดง")
    ico = ":material/expand_less:" if show_daily else ":material/expand_more:"
    if st.button(lbl, icon=ico, key="daily_council_toggle", width="stretch"):
        ss["show_daily_council"] = not show_daily
        st.rerun()
if not show_daily:
    st.caption(t("Hidden by default. Click Show to inspect the scored daily council from the ledger.",
                 "ซ่อนไว้เป็นค่าเริ่มต้น กดปุ่ม แสดง เพื่อดูผล Council รอบรายวันจาก ledger"))
    st.stop()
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
    prefetch(council_texts(meta))
    usage = meta.get("llm_usage") or {}
    tok = (usage.get("prompt_tokens") or 0) + (usage.get("output_tokens") or 0)
    usage_txt = f" · {usage.get('calls', 0)} {tr('llm_calls')} · {tok:,} {tr('tokens')}" if usage else ""
    action, _why = cr.recommend(float(row["prob_up"]), float(row["confidence"]), votes)
    with big:
        theme.hero_number(tr("council_prob"), actions.chip(action, float(row["prob_up"])),
                          f"{tr(row['direction'])}, conf {row['confidence']:.2f}{usage_txt}")
    if votes:
        probs = [float(v.get("prob_up", 0.5)) for v in votes]
        strongest = max(range(len(probs)), key=lambda i: abs(probs[i] - 0.5))
        theme.hero_bars(probs, [_persona_short(v.get("persona", "?")) for v in votes], highlight=strongest,
                        tag=f"{probs[strongest]:.2f}", scale=1.0, midline="0.50")

theme.action_cards([card_for(ticker, float(row["prob_up"]), float(row["confidence"]), votes,
                             f"{fmt_date(as_of, year=True)} · prob {row['prob_up']:.2f}")])

with st.container(key="sheet_votes"):
    theme.sheet_head(tr("votes"), f"{len(votes)} personas")
    if not votes:
        st.caption(tr("no_detail"))
    items = []
    for v in votes:
        d = v.get("vote", "flat")
        prob = v.get("prob_up")
        reason = th(v.get("reason", ""))
        short = reason if len(reason) <= 90 else reason[:87] + "…"
        has_p = isinstance(prob, (int, float))
        items.append(theme.row_html(
            str(v.get("persona", "?")), theme.esc(short), f"{tr(d)}" + (f" {prob:.2f}" if has_p else ""),
            {"up": "up", "down": "down"}.get(d, ""), prob if has_p else None, bar_color(d),
            f"{prob:.0%}" if has_p else "",
        ))
    theme.rows(items)
    if any(len(th(v.get("reason", ""))) > 90 for v in votes):
        with st.expander(tr("read_reasons")):
            for v in votes:
                st.markdown(f"**{v.get('persona', '?')}** · {tr(v.get('vote', 'flat'))}\n\n{th(v.get('reason', ''))}")

with st.container(key="sheet_news"):
    theme.sheet_head(tr("headlines"))
    heads = meta.get("headlines") or []
    st.markdown("\n".join(f"- {th(h)}" for h in heads) if heads else f"_{tr('no_detail')}_")
    theme.sheet_head(tr("summary"))
    st.markdown(th(meta.get("summary")) or f"_{tr('no_detail')}_")

with st.container(key="sheet_council_chart"):
    theme.sheet_head(tr("price_chart"), ticker)
    price_chart(ticker, allsig, ["council"])

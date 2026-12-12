"""History: every council run (from this dashboard and the scored daily run) with its BUY / HOLD / SELL / WAIT.
Scores moved to the Results page (views/results.py)."""

from __future__ import annotations

import streamlit as st

from app import runs, theme
from app.translate import council_texts, prefetch, th
from app import council_run as cr
from app.i18n import lang, tr
from app.views.common import ctx, fmt_date

PAGE = 20


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def history_rows(frames, dashboard_runs: list[dict]) -> list[dict]:
    """One list, newest first: dashboard runs (preview) and daily council signals (scored)."""
    out = []
    for d in dashboard_runs:
        rid = d.get("id") if isinstance(d, dict) else None
        if not isinstance(rid, str) or not rid:
            continue
        sig = d.get("signal") or {}
        out.append({"id": rid, "kind": "dashboard", "ticker": d.get("ticker", "?"), "when": d.get("finished_utc", ""),
                    "sort": rid[:15], "ok": d.get("ok", False), "prob": sig.get("prob_up"),
                    "conf": sig.get("confidence"), "votes": (sig.get("meta") or {}).get("votes"),
                    "meta": sig.get("meta") or {}, "error": d.get("error", ""), "hit": None,
                    "model": d.get("model", "")})
    sig = frames.signals
    sig = sig[sig["source"] == "council"] if not sig.empty else sig
    hits = {}
    if not frames.outcomes.empty:
        hits = dict(zip(frames.outcomes["signal_id"], frames.outcomes["hit"]))
    for r in sig.itertuples():
        meta = r.meta if isinstance(r.meta, dict) else {}
        out.append({"id": f"ledger_{r.id}", "kind": "daily", "ticker": r.ticker, "when": fmt_date(r.as_of, year=True),
                    "sort": r.as_of.strftime("%Y%m%dT2130"), "ok": True, "prob": float(r.prob_up),
                    "conf": float(r.confidence), "votes": meta.get("votes"), "meta": meta, "error": "",
                    "hit": hits.get(r.id), "model": ""})
    return sorted(out, key=lambda x: x["sort"], reverse=True)


def render_history() -> None:
    frames = ctx()["frames"]
    items_all = history_rows(frames, runs.list_runs())
    if not items_all:
        st.info(t("No council runs yet. Run one on the Council page.", "ยังไม่มีประวัติ ลองรันได้ที่หน้า Council"))
        return
    a, b = st.columns([2, 1])
    with a:
        pick = st.multiselect(tr("tickers"), sorted({x["ticker"] for x in items_all}), key="hist_tickers",
                              placeholder=t("All stocks", "ทุกหุ้น"))
    with b:
        kinds = st.segmented_control(t("Show", "แสดง"), ["dashboard", "daily"], default=["dashboard", "daily"],
                                     selection_mode="multi", key="hist_kinds",
                                     format_func={"dashboard": t("My runs", "ที่ฉันรัน"),
                                                  "daily": t("Daily (scored)", "รายวัน (นับคะแนน)")}.get)
    items = [x for x in items_all if (not pick or x["ticker"] in pick) and x["kind"] in (kinds or [])]
    with st.container(key="sheet_history"):
        theme.sheet_head(t("Council runs", "ประวัติการรัน Council"), f"{len(items)} " + t("runs", "รอบ"))
        rows = []
        ss_limit = st.session_state.get("hist_limit", PAGE)
        for x in items[:ss_limit]:
            if not x["ok"]:
                rows.append(theme.row_html(x["ticker"], theme.esc(f"{x['when']} · {x['error'][:120]}"),
                                           t("failed", "ล้มเหลว"), "down", None, "", ""))
                continue
            action, why = cr.recommend(x["prob"], x["conf"], x["votes"])
            kind = t("my run", "ที่ฉันรัน") if x["kind"] == "dashboard" else t("daily", "รายวัน")
            res = "" if x["hit"] is None else (" · ✓ " + t("right", "ทายถูก") if x["hit"] else " · ✗ " + t("wrong", "ทายผิด"))
            sub = theme.esc(f"{x['when']} · {kind} · prob {x['prob']:.2f} · conf {x['conf']:.2f}{res}")
            d = "up" if x["prob"] > 0.5 else ("down" if x["prob"] < 0.5 else "flat")
            rows.append(theme.row_html(x["ticker"], sub, f"{action} · {tr(action)}", action, x["prob"],
                                       theme.pal().DIRECTION_COLORS.get(d, theme.pal().SLATE), f"{x['prob']:.0%}"))
        theme.rows(rows)
        if len(items) > ss_limit:
            st.button(t(f"Show {min(PAGE, len(items) - ss_limit)} more", f"ดูเพิ่มอีก {min(PAGE, len(items) - ss_limit)} รอบ"),
                      key="hist_more", icon=":material/expand_more:",
                      on_click=lambda: st.session_state.update(hist_limit=ss_limit + PAGE))
        st.caption(tr("not_advice"))

    ok_items = [x for x in items if x["ok"]][:100]
    if ok_items:
        labels = {x["id"]: f"{x['ticker']} · {x['when']}" for x in ok_items}
        sel = st.selectbox(t("Open a run", "เปิดดูรายละเอียด"), list(labels), format_func=labels.get, key="hist_open")
        x = next(i for i in ok_items if i["id"] == sel)
        action, why = cr.recommend(x["prob"], x["conf"], x["votes"])
        theme.action_cards([theme.action_card(x["ticker"], action, tr(action), tr(f"why_{why}"),
                                              f"{x['when']} · prob {x['prob']:.2f}")])
        prefetch(council_texts(x["meta"]))
        for v in x["votes"] or []:
            st.markdown(f"**{v.get('persona', '?')}** · {tr(v.get('vote', 'flat'))} · {float(v.get('prob_up', 0.5)):.2f}"
                        f"  \n{th(v.get('reason', ''))}")
        if x["meta"].get("summary"):
            st.markdown("**" + tr("summary") + "**  \n" + th(x["meta"]["summary"]))
        if x["meta"].get("headlines"):
            st.markdown("**" + tr("headlines") + "**\n\n" + "\n".join(f"- {th(h)}" for h in x["meta"]["headlines"]))
        if x["kind"] == "dashboard":
            js = runs.session_json(x["id"])
            if js:
                st.download_button(t("Download full session (JSON)", "ดาวน์โหลด session เต็ม (JSON)"), js,
                                   file_name=f"council_{x['ticker']}_{x['id']}.json", mime="application/json",
                                   icon=":material/download:", key="hist_dl")

    mine = [x for x in items_all if x["kind"] == "dashboard"]
    if mine:
        with st.expander(t("Delete my runs", "ลบประวัติที่ฉันรัน"), icon=":material/delete:"):
            names = {x["id"]: f"{x['ticker']} · {x['when']}" for x in mine}
            chosen = st.multiselect(t("Runs to delete", "เลือกรอบที่จะลบ"), list(names), format_func=names.get,
                                    key="hist_del")
            sure = st.checkbox(t("I understand this cannot be undone", "เข้าใจแล้วว่าลบแล้วกู้คืนไม่ได้"), key="hist_sure")
            if st.button(t("Delete", "ลบ") + f" ({len(chosen)})", type="primary", disabled=not (chosen and sure),
                         key="hist_del_go"):
                n = runs.delete(chosen)
                st.toast(t(f"Deleted {n}", f"ลบแล้ว {n} รายการ"))
                st.rerun()


# ---- page -----------------------------------------------------------------------------------
render_history()

"""History: every council run (from this dashboard and the scored daily run) with its BUY / HOLD / SELL / WAIT,
and the scores tab: is there an edge? one row per source with ✓/✗ per criterion."""

from __future__ import annotations

import math

import pandas as pd
import streamlit as st

from app import charts, data, runs, theme
from app.scores import cached_scores, scoreboard_ci_fast
from app.translate import council_texts, prefetch, th
from app import council_run as cr
from app.i18n import lang, tr
from app.views.common import axis_labels, ctx, fmt_date, source_names

# Pre-registered in the project plan and README; do not change after results exist.
MIN_N = 30
BRIER_MAX = 0.24
HIT_MIN = 0.55
EXCESS_MIN = 0.0


def beats_baselines(gaps: dict | None) -> bool | None:
    """True if the source's Brier is lower than every baseline's on the same tickers and dates, with the whole 95%
    interval of the gap below 0; None when there is nothing to compare yet."""
    if not gaps or any(gaps.get(b) is None for b in data.BASELINES):
        return None
    if any(math.isnan(gaps[b]["hi"]) for b in data.BASELINES):
        return None
    return all(gaps[b]["hi"] < 0 for b in data.BASELINES)


def _nan(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def checks(row, beats: bool | None = None) -> dict[str, bool | None]:
    """Per-criterion result, judged on the whole 95% interval (README, Success Criteria): a criterion is met only
    when the interval clears the bar. None when the interval is undefined (too few dates / no non-flat signals)."""
    b_hi, h_lo, e_lo = row.get("brier_hi"), row.get("hit_rate_lo"), row.get("mean_excess_lo")
    return {
        "n": row["n"] >= MIN_N,
        "brier": None if _nan(b_hi) else b_hi <= BRIER_MAX,
        "hit": None if _nan(h_lo) else h_lo > HIT_MIN,
        "excess": None if _nan(e_lo) else e_lo > EXCESS_MIN,
        "baselines": beats,
    }


def verdict(row, beats: bool | None = None) -> str:
    """'early' | 'pass' | 'fail'. Passing needs every criterion, including beating both baselines."""
    c = checks(row, beats)
    if not c["n"]:
        return "early"
    return "pass" if all(c[k] is True for k in ("brier", "hit", "excess", "baselines")) else "fail"


def overall(sb, beats: dict[str, bool | None]) -> tuple[str, list[str]]:
    """'edge' (with passing sources) | 'none' | 'early'."""
    v = {r["source"]: verdict(r, beats.get(r["source"])) for _, r in sb.iterrows()}
    winners = [s for s, x in v.items() if x == "pass"]
    if winners:
        return "edge", winners
    if v and all(x == "fail" for x in v.values()):
        return "none", []
    return "early", []


def fmt_ci(row, name: str, kind: str) -> str:
    """'0.231 [0.210–0.252]' for brier, '58% [51–64%]' for rates, '+0.40% [−0.20…+1.00%]' for returns."""
    v, lo, hi = row.get(name), row.get(f"{name}_lo"), row.get(f"{name}_hi")
    if _nan(v):
        return "–"
    if kind == "brier":
        main, rng = f"{v:.3f}", (None if _nan(lo) else f"{lo:.3f}–{hi:.3f}")
    elif kind == "rate":
        main, rng = f"{v:.0%}", (None if _nan(lo) else f"{lo * 100:.0f}–{hi:.0%}")
    else:
        main, rng = f"{v:+.2%}", (None if _nan(lo) else f"{lo:+.2%} … {hi:+.2%}")
    return main + (f" [{rng}]" if rng else "")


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
        for x in items[:100]:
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
tab_runs, tab_scores = st.tabs([t("Run history", "ประวัติการรัน"), t("Scores", "คะแนนความแม่น")])
with tab_runs:
    render_history()

with tab_scores:
    c = ctx()
    out = c["outcomes"]
    base_out = c.get("baselines")
    if out.empty:
        st.info(tr("no_outcomes"))
        st.stop()

    cand = c.get("candidates")
    cand = cand if cand is not None and not cand.empty else None
    order = [x for x in data.SOURCES + data.CANDIDATES if x in set(out["source"]) | set(
        cand["source"] if cand is not None else [])]
    allout = out if cand is None else pd.concat([out, cand], ignore_index=True)
    with st.spinner(t("Computing 95% ranges…", "กำลังคำนวณช่วงความเชื่อมั่น 95%…")):
        sb_all, gaps = cached_scores(allout, base_out, tuple(order))
    sb_all = sb_all.set_index("source").reindex(order).reset_index()
    beats = {src: beats_baselines(gaps.get(src)) for src in sb_all["source"]}
    sb = sb_all[sb_all["source"].isin(data.SOURCES)]
    state, winners = overall(sb, beats)
    min_n = int(sb["n"].min()) if not sb.empty else 0
    headline = {"edge": f"{tr('verdict_edge')}: " + ", ".join(tr(w) for w in winners),
                "none": tr("verdict_none"), "early": tr("verdict_early")}[state]

    with st.container(key="hero_score"):
        theme.hero_number(tr("sb_title"), headline, f"{tr('lowest_n')} {min_n}/{MIN_N}", align="left")
        days = sorted(out["as_of"].unique())
        counts = data.per_day(out, days)
        theme.hero_bars(counts, axis_labels(days), highlight=len(days) - 1,
                        tag=str(counts[-1]), title=tr("scored_per_day"))
        theme.hero_meta(theme.esc(tr("sb_criteria")), theme.esc(tr("returns_from_open")))

    def source_rows(frame) -> list[str]:
        items = []
        for _, r in frame.iterrows():
            v = verdict(r, beats.get(r["source"]))
            chip = {"early": tr("too_early"), "pass": tr("pass"), "fail": tr("fail")}[v]
            kind = {"early": "warn", "pass": "up", "fail": "down"}[v]
            sub = theme.esc(f"Brier {fmt_ci(r, 'brier', 'brier')} · Hit {fmt_ci(r, 'hit_rate', 'rate')} · "
                            f"Excess {fmt_ci(r, 'mean_excess', 'ret')}")
            sub += "<br>" + theme.esc(f"vs SPY: Brier {fmt_ci(r, 'brier_vs_spy', 'brier')} · "
                                      f"Hit {fmt_ci(r, 'hit_vs_spy', 'rate')} · {int(r['n_dates'])} "
                                      + t("days", "วัน"))
            ck = checks(r, beats.get(r["source"]))
            labels = {"n": f"n ≥ {MIN_N}", "brier": f"Brier ≤ {BRIER_MAX}", "hit": f"Hit > {HIT_MIN:.0%}",
                      "excess": "Excess > 0", "baselines": tr("beats_baselines")}
            chips = "".join(
                f'<span class="check {"ok" if ok else ("no" if ok is False else "")}">'
                f'{"✓" if ok else ("✗" if ok is False else "–")} {labels[k]}</span>'
                for k, ok in ck.items()
            )
            frac = min(1.0, r["n"] / MIN_N)
            items.append(theme.row_html(tr(r["source"]), sub, chip, kind, frac, theme.pal().ACCENT,
                                        f"{int(r['n'])}/{MIN_N}", f'<div class="checks">{chips}</div>'))
        return items

    with st.container(key="sheet_sources"):
        theme.sheet_head(tr("sources_title"))
        theme.rows(source_rows(sb))
        st.caption(tr("ci_rule"))

    cand_sb = sb_all[sb_all["source"].isin(data.CANDIDATES)]
    if not cand_sb.empty:
        with st.container(key="sheet_candidates"):
            theme.sheet_head(tr("candidates_title"), tr("candidates_aside"))
            theme.rows(source_rows(cand_sb))

    if base_out is not None and not base_out.empty:
        bsb = scoreboard_ci_fast(base_out, n_boot=0)
        with st.container(key="sheet_baselines"):
            theme.sheet_head(tr("baselines_title"), tr("baselines_aside"))
            items = []
            for _, r in bsb.iterrows():
                hit = "–" if math.isnan(r["hit_rate"]) else f"{r['hit_rate']:.0%}"
                items.append(theme.row_html(
                    tr(r["source"]), theme.esc(f"{tr('baseline_sub')} · Hit {hit} · n {int(r['n'])}"),
                    f"Brier {r['brier']:.3f}", "", None, "", ""))
            theme.rows(items)

    with st.container(key="sheet_charts"):
        with st.expander(tr("details_charts"), icon=":material/insights:"):
            names = source_names()
            names.update({b: tr(b) for b in data.BASELINES})
            st.plotly_chart(charts.fig_cumulative_brier(out, names, tr("brier_over_time"), baselines=base_out),
                            use_container_width=True)
            st.plotly_chart(charts.fig_calibration(out, names, tr("calibration"), tr("predicted"), tr("actual"),
                                                   tr("perfect")), use_container_width=True)
            st.plotly_chart(charts.fig_cumulative_excess(out, names, tr("cum_excess")), use_container_width=True)

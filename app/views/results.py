"""Results: is there an edge? Scores against the pre-registered criteria, paper equity and drawdown vs SPY,
calibration, and the new version's closed trades."""

from __future__ import annotations

import math

import pandas as pd
import streamlit as st

from app import charts, data, perf, theme
from app.i18n import lang, tr
from app.scores import cached_scores, scoreboard_ci_fast
from app.verdict import BRIER_MAX, EXCESS_MIN, HIT_MIN, MIN_N, beats_baselines, checks, fmt_ci, overall, verdict
from app.views.common import ctx, fmt_date, source_names


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


c = ctx()
all_out = c.get("all_outcomes", c["outcomes"])
picked = set(c["sources"])  # sidebar filter applies to the original sources; the new ones always show
main_src = [s for s in data.SOURCES if s in picked] + data.V2_SOURCES
out = all_out[all_out["source"].isin(main_src)] if not all_out.empty else all_out
cand = all_out[all_out["source"].isin(data.CANDIDATES)] if not all_out.empty else all_out
base_out = all_out[all_out["source"].isin(data.BASELINES + data.EXTRA_BASELINES)] if not all_out.empty else all_out
trades = c.get("trades")
names = source_names()
names.update({s: tr(s) for s in data.V2_SOURCES + data.CANDIDATES + data.BASELINES + data.EXTRA_BASELINES})
sample = c["frames"].mode == "sample"

if out.empty:
    st.info(tr("no_outcomes"))
    st.stop()

order = [x for x in main_src + data.CANDIDATES if x in set(out["source"]) | set(cand["source"])]
allout = pd.concat([out, cand], ignore_index=True)
with st.spinner(t("Computing 95% ranges…", "กำลังคำนวณช่วงความเชื่อมั่น 95%…")):
    sb_all, gaps = cached_scores(allout, base_out[base_out["source"].isin(data.BASELINES)], tuple(order))
sb_all = sb_all.set_index("source").reindex(order).reset_index()
beats = {src: beats_baselines(gaps.get(src)) for src in sb_all["source"]}
sb = sb_all[sb_all["source"].isin(main_src)]
state, winners = overall(sb, beats)
min_n = int(sb["n"].min()) if not sb.empty else 0
headline = {"edge": f"{tr('verdict_edge')}: " + ", ".join(names.get(w, w) for w in winners),
            "none": tr("verdict_none"), "early": tr("verdict_early")}[state]
if state == "early":
    # some sources may already be judged while others are still collecting: say both, never only "too early"
    judged = [r["source"] for _, r in sb.iterrows() if verdict(r, beats.get(r["source"])) == "fail"]
    if judged:
        headline = (", ".join(names.get(x, x) for x in judged) + ": " + tr("verdict_none")
                    + t(" · the rest are still collecting", " · ที่เหลือยังเก็บข้อมูลไม่ครบ"))

with st.container(key="hero_score"):
    theme.hero_top(tr("sb_title"), theme.esc(t("rules set before seeing results", "เกณฑ์ตั้งไว้ก่อนเห็นผล")))
    st.markdown(f'<div class="hero-big left{" long" if len(headline) > 22 else ""}">{theme.esc(headline)}</div>',
                unsafe_allow_html=True)
    n_by = out.groupby("source").size()
    st.markdown(theme.progress_rows([(names.get(s_, s_), int(n_by.get(s_, 0)), MIN_N) for s_ in main_src
                                     if s_ in n_by.index]), unsafe_allow_html=True)
    st.markdown('<div class="hero-note">' + theme.esc(t(
        f"Scored signals per source. A verdict needs {MIN_N}. Returns run from the next open to the close 5 "
        "trading days later.",
        f"จำนวนสัญญาณที่ปิดผลแล้วของแต่ละแหล่ง ต้องครบ {MIN_N} ถึงจะตัดสินได้ ผลตอบแทนวัดจากราคาเปิดวันถัดไป "
        "ถึงราคาปิดอีก 5 วันทำการ")) + "</div>", unsafe_allow_html=True)

tab_scores, tab_eq, tab_cal, tab_tr = st.tabs([tr("tab_scores"), tr("tab_equity"), tr("tab_calib"), tr("tab_trades")])


def plain_line(r, beats_: bool | None) -> str:
    """One sentence a non-statistician can read: how often it was right, and what that means so far."""
    n = int(r["n"])
    hit = r.get("hit_rate")
    right = (t(f"Right {hit:.0%} of the time over {n} signals", f"ทายทิศถูก {hit:.0%} จาก {n} สัญญาณ")
             if hit is not None and not math.isnan(hit) else t(f"{n} signals scored", f"ปิดผลแล้ว {n} สัญญาณ"))
    v = verdict(r, beats_)
    if v == "early":
        why = t(f"too few to judge, needs {MIN_N}", f"ยังน้อยไป ต้องครบ {MIN_N} ถึงจะตัดสิน")
    elif v == "pass":
        why = t("passes every rule and beats guessing", "ผ่านทุกเกณฑ์ และดีกว่าการเดา")
    else:
        ck = checks(r, beats_)
        if ck["baselines"] is False:
            why = t("not better than guessing yet", "ยังไม่ดีกว่าการสุ่มเดา")
        elif ck["excess"] is not True:
            why = t("following it has not beaten SPY", "ทำตามแล้วยังไม่ชนะ SPY")
        elif ck["hit"] is not True:
            why = t(f"not clearly above {HIT_MIN:.0%} right", f"ยังทายถูกไม่เกิน {HIT_MIN:.0%} อย่างชัดเจน")
        else:
            why = t("its probabilities are not sharp enough", "ตัวเลขความน่าจะเป็นยังไม่แม่นพอ")
    return f"{right} · {why}"


def source_rows(frame) -> list[str]:
    items = []
    for _, r in frame.iterrows():
        b_ = beats.get(r["source"])
        v = verdict(r, b_)
        chip = {"early": tr("too_early"), "pass": tr("pass"), "fail": tr("fail")}[v]
        kind = {"early": "warn", "pass": "up", "fail": "down"}[v]
        lede = f'<span class="lede">{theme.esc(plain_line(r, b_))}</span>'
        stats_ = theme.esc(f"Brier {fmt_ci(r, 'brier', 'brier')} · Hit {fmt_ci(r, 'hit_rate', 'rate')} · "
                           f"Excess {fmt_ci(r, 'mean_excess', 'ret')}")
        stats_ += "<br>" + theme.esc(f"vs SPY: Brier {fmt_ci(r, 'brier_vs_spy', 'brier')} · "
                                     f"Hit {fmt_ci(r, 'hit_vs_spy', 'rate')} · {int(r['n_dates'])} " + t("days", "วัน"))
        ck = checks(r, b_)
        labels = {"n": f"n ≥ {MIN_N}", "brier": f"Brier ≤ {BRIER_MAX}", "hit": f"Hit > {HIT_MIN:.0%}",
                  "excess": f"Excess > {EXCESS_MIN:g}", "baselines": tr("beats_baselines")}
        chips = "".join(
            f'<span class="check {"ok" if ok else ("no" if ok is False else "")}">'
            f'{"✓" if ok else ("✗" if ok is False else "–")} {labels[k]}</span>' for k, ok in ck.items())
        more = (f'<details class="stats"><summary>{theme.esc(t("Numbers and rules", "ตัวเลขและเกณฑ์"))}</summary>'
                f'<div class="row-sub">{stats_}</div><div class="checks">{chips}</div></details>')
        frac = min(1.0, r["n"] / MIN_N)
        title = names.get(r["source"], r["source"])
        items.append(theme.row_html(title, lede, chip, kind, frac, theme.pal().ACCENT, f"{int(r['n'])}/{MIN_N}",
                                    more))
    return items


with tab_scores:
    v1 = sb[sb["source"].isin(data.SOURCES)]
    if not v1.empty:
        with st.container(key="sheet_sources"):
            theme.sheet_head(tr("sources_title"))
            theme.rows(source_rows(v1))
            st.caption(tr("ci_rule"))
    v2 = sb[sb["source"].isin(data.V2_SOURCES)]
    if not v2.empty:
        with st.container(key="sheet_v2"):
            theme.sheet_head(t("New version", "เวอร์ชันใหม่"), tr("sample_badge") if sample else
                             t("same criteria, runs beside the original", "เกณฑ์เดียวกัน วิ่งคู่ขนานกับของเดิม"))
            theme.rows(source_rows(v2))
    cand_sb = sb_all[sb_all["source"].isin(data.CANDIDATES)]
    if not cand_sb.empty:
        with st.container(key="sheet_candidates"):
            theme.sheet_head(tr("candidates_title"), tr("candidates_aside"))
            theme.rows(source_rows(cand_sb))
    with st.container(key="sheet_hit_time"):
        theme.sheet_head(t("Right-call rate over time", "อัตราทายถูกตามเวลา"),
                         t("shaded = rough 95% range", "แถบจาง = ช่วงคร่าวๆ 95%"))
        srcs = [x for x in order if x in set(allout["source"])]
        if srcs:
            pick = st.segmented_control(t("Source", "แหล่ง"), srcs, default=srcs[0], key="hit_src",
                                        format_func=lambda x: names.get(x, x), label_visibility="collapsed") or srcs[0]
            pal_ = theme.pal()
            st.plotly_chart(charts.fig_hit_over_time(charts.hit_over_time(allout, pick), names.get(pick, pick),
                                                     pal_.SOURCE_COLORS.get(pick, pal_.NAVY), HIT_MIN,
                                                     t(f"{HIT_MIN:.0%} bar", f"เกณฑ์ {HIT_MIN:.0%}"),
                                                     t("coin flip", "โยนเหรียญ")),
                            width="stretch", theme=None, key="hit_time_chart")
            st.caption(t("The shaded band assumes signals are independent, so it is narrower than the range the "
                         "verdict uses. Read it for the trend; the verdict above is the official one.",
                         "แถบจางคิดแบบให้แต่ละสัญญาณเป็นอิสระกัน จึงแคบกว่าช่วงที่ใช้ตัดสินจริง ใช้ดูแนวโน้ม "
                         "ส่วนคำตัดสินด้านบนคือผลทางการ"))
    if not base_out.empty:
        bsb = scoreboard_ci_fast(base_out, n_boot=0)
        with st.container(key="sheet_baselines"):
            theme.sheet_head(tr("baselines_title"), tr("baselines_aside"))
            items = []
            for _, r in bsb.iterrows():
                hit = "–" if math.isnan(r["hit_rate"]) else f"{r['hit_rate']:.0%}"
                items.append(theme.row_html(
                    names.get(r["source"], r["source"]), theme.esc(f"{tr('baseline_sub')} · Hit {hit} · n {int(r['n'])}"),
                    f"Brier {r['brier']:.3f}", "", None, "", ""))
            theme.rows(items)
    with st.expander(t("What the words mean", "ศัพท์ในหน้านี้หมายถึงอะไร"), icon=":material/help:"):
        st.markdown(t(
            "- **Brier**: how far the probabilities were from what happened. 0 = perfect, 0.25 = a coin flip. "
            "Lower is better.\n- **Hit**: share of up/down calls that went the right way.\n"
            "- **Excess**: average return of following the signal, minus SPY over the same days, after costs.\n"
            "- **vs SPY**: the same scores, but asking 'did it beat SPY' instead of 'did it go up'.\n"
            "- **Range [a–b]**: 95% range. A rule counts as met only when the whole range clears the bar.\n"
            "- **n**: how many signals have been scored.\n- **R**: profit or loss of a trade measured in "
            "units of its planned risk (entry to stop). +2 R = won twice what it risked.",
            "- **Brier**: ความน่าจะเป็นที่ทายห่างจากผลจริงแค่ไหน 0 = เป๊ะ 0.25 = เท่าโยนเหรียญ ยิ่งต่ำยิ่งดี\n"
            "- **Hit**: สัดส่วนที่ทายทิศขึ้น/ลงถูก\n- **Excess**: ผลตอบแทนเฉลี่ยถ้าทำตามสัญญาณ ลบด้วย SPY "
            "ช่วงเดียวกัน หลังหักค่าธรรมเนียม\n- **vs SPY**: คะแนนเดียวกัน แต่ถามว่า 'ชนะ SPY ไหม' แทน 'ขึ้นไหม'\n"
            "- **ช่วง [a–b]**: ช่วงความเชื่อมั่น 95% จะนับว่าผ่านเมื่อทั้งช่วงผ่านเกณฑ์\n"
            "- **n**: จำนวนสัญญาณที่ปิดผลแล้ว\n- **R**: กำไรขาดทุนของเทรด วัดเป็นเท่าของความเสี่ยงที่วางไว้ "
            "(จากจุดเข้าถึง stop) +2 R = ได้กำไรสองเท่าของที่ยอมเสี่ยง"))
    with st.expander(tr("brier_over_time"), icon=":material/timeline:"):
        st.plotly_chart(charts.fig_cumulative_brier(out, names, "", baselines=base_out), width="stretch", theme=None)


def pick_source(key: str, frame: pd.DataFrame, prefer: list[str]) -> str | None:
    have = [s for s in main_src + data.CANDIDATES + data.BASELINES + data.EXTRA_BASELINES
            if not frame.empty and s in set(frame["source"])]
    if not have:
        return None
    default = next((s for s in prefer if s in have), have[0])
    return st.selectbox(tr("sources"), have, index=have.index(default), key=key, format_func=lambda s: names.get(s, s))


def pct(x: float) -> str:
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:+.1%}"


with tab_eq:
    with st.container(key="sheet_equity"):
        theme.sheet_head(t("Paper equity vs holding SPY", "เงินทุนจำลอง เทียบถือ SPY"),
                         t("rule fixed in advance", "กติกาล็อกไว้ล่วงหน้า"))
        src = pick_source("eq_src", all_out, ["quant_5d", "combined_v2", "combined", "quant"])
        curve = perf.equity_curve(all_out, src) if src else pd.DataFrame()
        if curve.empty:
            st.caption(tr("no_outcomes"))
        else:
            s = perf.summary(curve)
            theme.stats([
                theme.stat(t("Total", "ผลรวม"), pct(s["total"]),
                           t("SPY ", "ถือ SPY ") + pct(s["spy_total"]) + (t(", ahead", " ชนะ") if s["total"] > s["spy_total"]
                                                                       else t(", behind", " แพ้")),
                           "up" if s["total"] > 0 else ("down" if s["total"] < 0 else "")),
                theme.stat(t("Worst drop from a peak", "ร่วงจากจุดสูงสุดหนักสุด"), f"{s['max_dd']:.1%}",
                           t("SPY ", "ถือ SPY ") + f"{s['spy_max_dd']:.1%}"),
                theme.stat(t("Days beating SPY", "วันที่ชนะ SPY"),
                           "–" if math.isnan(s["beat_spy_days"]) else f"{s['beat_spy_days']:.0%}",
                           f"{s['trade_days']}/{s['days']} " + t("days with a buy", "วันที่มีซื้อ")),
            ])
            st.plotly_chart(charts.fig_equity(curve, names.get(src, src), "SPY", t("Return", "ผลตอบแทน"),
                                              t("Drawdown from peak", "ร่วงจากจุดสูงสุด")), width="stretch", theme=None)
            st.caption(t("Rule: each day buy that source's 'up' signals with the highest probability (at most 5), equal "
                         "weight, at the next open; sell at the close 5 sessions later. Each day gets 1/5 of the money, "
                         "days without a buy stay in cash, 0.1% cost per trade. SPY gets the same days.",
                         "กติกา: ทุกวันซื้อหุ้นที่ source นั้นชี้ 'ขึ้น' และมั่นใจสูงสุดไม่เกิน 5 ตัว น้ำหนักเท่ากัน ที่ราคาเปิด"
                         "วันถัดไป แล้วขายตอนปิดอีก 5 วันทำการ แต่ละวันใช้เงิน 1/5 ของพอร์ต วันที่ไม่มีหุ้นให้ซื้อถือเงินสด "
                         "หักค่าธรรมเนียม 0.1% ต่อรอบ SPY ใช้วันเดียวกัน")
                       + (" · " + tr("sample_badge") if sample else ""))

with tab_cal:
    with st.container(key="sheet_calib"):
        theme.sheet_head(t("When it says 70%, does it go up 7 times in 10?", "บอก 70% แล้วขึ้นจริง 7 ใน 10 ไหม"))
        src = pick_source("cal_src", all_out, ["combined_v2", "quant_5d", "combined", "council"])
        if src:
            table = perf.calibration_table(all_out, src)
            color = theme.pal().SOURCE_COLORS.get(src, theme.pal().ACCENT)
            st.plotly_chart(charts.fig_calibration_one(table, names.get(src, src), color, "", tr("predicted"),
                                                       tr("actual"), tr("perfect")), width="stretch", theme=None)
            st.caption(t("Dots on the dotted line = the probabilities can be taken at face value. Above the line = it "
                         "was too cautious; below = too sure. Bigger dot = more signals; under ~30 per dot it is noise.",
                         "จุดอยู่บนเส้นประ = เชื่อตัวเลขความน่าจะเป็นได้ตรงๆ · เหนือเส้น = ระวังเกินไป · ใต้เส้น = มั่นใจเกินไป "
                         "· จุดใหญ่ = สัญญาณเยอะ ถ้าต่ำกว่า ~30 ต่อจุดยังเป็นแค่ noise"))

with tab_tr:
    with st.container(key="sheet_trades"):
        theme.sheet_head(t("Closed paper trades (new version)", "เทรดจำลองที่ปิดแล้ว (เวอร์ชันใหม่)"),
                         tr("sample_badge") if sample else t("target / stop / time", "แตะเป้า / หลุด stop / หมดเวลา"))
        if trades is None or trades.empty:
            st.caption(t("Appears when Quant 5D starts closing trades.", "จะแสดงเมื่อ Quant 5 วัน เริ่มปิดเทรด"))
        else:
            tr_ = trades.dropna(subset=["r_multiple"])
            win = float((tr_["r_multiple"] > 0).mean()) if len(tr_) else float("nan")
            avg_r = float(tr_["r_multiple"].mean()) if len(tr_) else float("nan")
            vs_spy = float((tr_["ret"] - tr_["spy_ret"]).mean()) if len(tr_) else float("nan")
            theme.stats([
                theme.stat(t("Trades", "จำนวนเทรด"), f"{len(tr_)}", t("closed", "ปิดแล้ว")),
                theme.stat(t("Win rate", "อัตราชนะ"), "–" if math.isnan(win) else f"{win:.0%}"),
                theme.stat(t("Average R", "กำไรเฉลี่ย (R)"), "–" if math.isnan(avg_r) else f"{avg_r:+.2f} R",
                           t("1 R = distance to the stop", "1 R = ระยะถึง stop"), "up" if avg_r > 0 else "down"),
                theme.stat(t("vs SPY per trade", "เทียบ SPY ต่อเทรด"), pct(vs_spy), t("same days", "ช่วงเดียวกัน"),
                           "up" if vs_spy > 0 else "down"),
                theme.stat(t("Average hold", "ถือเฉลี่ย"), f"{tr_['hold_days'].mean():.1f} " + t("days", "วัน")),
            ])
            st.plotly_chart(charts.fig_r_multiples(tr_, t("Result per trade (R)", "ผลต่อเทรด (R)")),
                            width="stretch", theme=None)
            reason = {"target": t("target", "แตะเป้า"), "stop": "stop", "time": t("time", "ครบเวลา"),
                      "flip": t("signal flip", "สัญญาณกลับ"), "trail": "trailing stop"}
            show = tr_.sort_values("exit_date", ascending=False).head(50)
            theme.html_table([{
                "ticker": r.ticker, "entry": fmt_date(r.entry_date), "exit": fmt_date(r.exit_date),
                "why": reason.get(r.exit_reason, r.exit_reason), "r": r.r_multiple, "ret": r.ret * 100,
                "spy": r.spy_ret * 100, "days": r.hold_days,
            } for r in show.itertuples()], [
                ("ticker", t("Stock", "หุ้น"), "text"), ("entry", t("Entry", "เข้า"), "text"),
                ("exit", t("Exit", "ออก"), "text"), ("why", t("Why", "เหตุผล"), "text"), ("r", "R", "r"),
                ("ret", t("Return", "ผลตอบแทน"), "signed"), ("spy", "SPY", "signed"), ("days", t("Days", "วัน"), "int"),
            ])

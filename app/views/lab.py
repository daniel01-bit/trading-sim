"""Strategies on trial: the two research candidates (reversal, news_split) recorded every day. They are scored like
council and quant (see History → Scores) but never turn into BUY / SELL advice."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import theme
from app.i18n import lang, tr
from app.live_lab import live_candidates
from app.views.common import bar_color, ctx, fmt_date

DEFAULT_TICKERS = ["NVDA", "AAPL", "MSFT", "AMD", "TSLA"]

ss = st.session_state


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def meta_of(r) -> dict:
    m = r.get("meta") if hasattr(r, "get") else None
    return m if isinstance(m, dict) else {}


def leaning(prob: float) -> tuple[str, str]:
    if prob >= 0.55:
        return t("leans up", "เอียงขึ้น"), "up"
    if prob <= 0.45:
        return t("leans down", "เอียงลง"), "down"
    return t("no view", "ไม่มีความเห็น"), ""


st.title(tr("nav_lab"))
st.caption(t(
    "Two simple rules on trial since 1 Dec 2026, recorded every trading day on 30 stocks. Both look only at how far a "
    "stock moved against SPY on the day, measured in its usual daily swings (z). Reversal bets the move fades. "
    "News split does the same on quiet days, but when there was news it bets the move continues. The two differ only "
    "on news days, so comparing them tests whether news matters. They are scored like the council and quant, "
    "but they are research only: no BUY / SELL here.",
    "กฎง่ายๆ 2 ตัวที่เริ่มทดลองตั้งแต่ 1 ธ.ค. 2026 บันทึกทุกวันทำการกับหุ้น 30 ตัว ทั้งคู่ดูแค่ว่าวันนั้นหุ้นขยับต่างจาก SPY "
    "แรงแค่ไหน เทียบกับการแกว่งปกติของมัน (z) Reversal เดาว่าการขยับจะกลับตัว News split ทำแบบเดียวกันในวันที่ไม่มีข่าว "
    "แต่ถ้ามีข่าว จะเดาว่าหุ้นไปต่อทางเดิม สองตัวนี้ต่างกันแค่วันที่มีข่าว เลยใช้ทดสอบได้ว่าข่าวมีผลจริงไหม "
    "นับคะแนนแบบเดียวกับ council และ quant แต่เป็นงานวิจัยเท่านั้น ไม่มีคำแนะนำซื้อ/ขาย",
))

c = ctx()
sig = c.get("candidate_signals")
sig = sig if sig is not None else pd.DataFrame(columns=["ticker", "as_of", "source", "prob_up", "direction", "meta"])
watch = list(ss.get("watch") or [])
# Stocks to show now: My stocks, else the council's five. Any of them the daily run has not recorded for the
# latest closed session are computed on the spot (same rules; shown only, not scored).
follow = watch or DEFAULT_TICKERS
latest = sig["as_of"].max() if not sig.empty else None
have = set(sig.loc[sig["as_of"] == latest, "ticker"]) if latest is not None else set()
todo = [tk for tk in follow if tk not in have]
live_rows = []
if todo:
    with st.spinner(t(f"Computing {', '.join(todo)}…", f"กำลังคำนวณ {', '.join(todo)}…")):
        for tk in todo:
            live_rows += live_candidates(tk)
if live_rows:
    live_df = pd.DataFrame(live_rows)
    if latest is not None and live_df["as_of"].max() <= latest:  # the ledger already has that day: keep it
        live_df = live_df[~live_df["ticker"].isin(have)]
    sig = pd.concat([sig.assign(live=False), live_df], ignore_index=True)
if sig.empty:
    st.info(t("Could not load prices right now. The daily run records these rules after each US close "
              "(04:30 Thai time).",
              "ตอนนี้โหลดราคาไม่ได้ ระบบรายวันจะบันทึกกฎเหล่านี้หลังตลาดสหรัฐปิดทุกวัน (04:30 น. เวลาไทย)"))
    st.stop()

days = sorted(sig["as_of"].unique(), reverse=True)
labels = {d: fmt_date(d, year=True) for d in days}
day = sig[sig["as_of"] == days[0]]
with st.container(key="hero_lab"):
    a, b = st.columns([1, 2], vertical_alignment="center")
    with a:
        as_of = st.selectbox(tr("as_of"), days, format_func=labels.get, label_visibility="collapsed", key="lab_day")
    day = sig[sig["as_of"] == as_of]
    wide = {}
    for _, r in day.iterrows():
        wide.setdefault(r["ticker"], {})[r["source"]] = r
    n_news = sum(1 for v in wide.values() if meta_of(v.get("news_split", {})).get("has_news"))
    with b:
        theme.hero_number(t("Stocks with news that day", "หุ้นที่มีข่าววันนั้น"),
                          f"{n_news} / {len(wide)}",
                          t("on these, news split follows the move instead of fading it",
                            "หุ้นกลุ่มนี้ News split จะเดาว่าไปต่อ แทนที่จะเดาว่ากลับตัว"))
    moves = sorted(wide.items(), key=lambda kv: -abs(meta_of(next(iter(kv[1].values()))).get("z", 0.0) or 0.0))[:16]
    if moves:
        zs = [float(meta_of(next(iter(v.values()))).get("z", 0.0) or 0.0) for _, v in moves]
        theme.hero_diverging([min(1.0, max(0.0, 0.5 + z / 6)) for z in zs], [k for k, _ in moves],
                             texts=[f"{z:+.1f}" for z in zs],
                             title=t("Biggest moves vs SPY that day (z)", "หุ้นที่ขยับต่างจาก SPY แรงสุดวันนั้น (z)"),
                             hint=t("up = beat SPY, down = lagged SPY", "แท่งขึ้น = ชนะ SPY · แท่งลง = แพ้ SPY"))

with st.container(key="sheet_lab"):
    theme.sheet_head(t("My stocks", "หุ้นที่สนใจ") if watch else t("All stocks, biggest moves first",
                                                                   "ทุกหุ้น เรียงจากขยับแรงสุด"),
                     fmt_date(as_of, year=True))
    items = []
    for tk, srcs in moves if not watch else sorted(wide.items()):
        rv, ns = srcs.get("reversal"), srcs.get("news_split")
        m = meta_of(ns if ns is not None else rv)
        z, rel = m.get("z"), m.get("rel_return")
        parts = []
        if rel is not None and z is not None:
            parts.append(t(f"moved {rel:+.1%} vs SPY (z {z:+.2f})", f"ขยับ {rel:+.1%} เทียบ SPY (z {z:+.2f})"))
        nm = meta_of(ns)
        if ns is not None:
            parts.append(t(f"{nm.get('n_news', 0)} headlines → follow the move", f"ข่าว {nm.get('n_news', 0)} ข่าว → เดาว่าไปต่อ")
                         if nm.get("has_news") else t("no news → fade the move", "ไม่มีข่าว → เดาว่ากลับตัว"))
        probs = []
        if rv is not None:
            probs.append(f"{tr('reversal')} {float(rv['prob_up']):.2f}")
        if ns is not None:
            probs.append(f"{tr('news_split')} {float(ns['prob_up']):.2f}")
        main = ns if ns is not None else rv
        if bool(main.get("live", False) is True):
            probs.append(t("computed now, not scored", "คำนวณสด ไม่นับคะแนน"))
        word, kind = leaning(float(main["prob_up"]))
        items.append(theme.row_html(tk, theme.esc(" · ".join(parts)) + "<br>" + theme.esc(" · ".join(probs)),
                                    word, kind, float(main["prob_up"]), bar_color(str(main["direction"])),
                                    f"{float(main['prob_up']):.0%}"))
    if watch:
        missing = [w for w in watch if w not in wide]
        for tk in missing:
            items.append(theme.row_html(tk, theme.esc(t("not in the 30-stock universe or no signal that day",
                                                       "ไม่อยู่ใน 30 หุ้นที่ระบบรัน หรือวันนั้นไม่มีสัญญาณ")),
                                        "–", "", None, "", ""))
    theme.rows(items)
    st.caption(t("Research only, not advice. How these rules score: History → Scores → Candidate strategies.",
                 "งานวิจัยเท่านั้น ไม่ใช่คำแนะนำการลงทุน ดูคะแนนได้ที่ ประวัติ → คะแนนความแม่น → กลยุทธ์ที่กำลังทดลอง"))
    st.page_link("views/history.py", label=t("Open the scores", "เปิดดูคะแนน"), icon=":material/history:")


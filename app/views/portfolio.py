"""Paper portfolio: the new version's book (quant_5d plans marked selected, up to 10 positions, max 30% per sector).
Open positions with today's price against their target and stop, then closed trades and their running profit against
holding SPY with the same money over the same days."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app import plan, prices, status, theme
from app.i18n import lang, tr
from app.views.common import ctx, fmt_date

EXIT_TH = {"target": ("hit target", "ถึงเป้า"), "stop": ("stopped out", "โดน stop"), "time": ("time up", "ครบเวลา"),
           "flip": ("signal flipped", "สัญญาณกลับข้าง"), "trail": ("trailing stop", "trailing stop")}


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def open_positions(signals: pd.DataFrame, trades: pd.DataFrame) -> pd.DataFrame:
    """Selected buy plans that have no closed trade yet and are still inside their holding window."""
    if signals.empty:
        return pd.DataFrame()
    s = signals[signals["source"] == plan.PLAN_SOURCE]
    if s.empty:
        return pd.DataFrame()
    s = s.assign(plan=s["meta"].map(plan.plan_of))
    s = s[s["plan"].map(lambda p: bool(p) and p.get("action") == "buy" and bool(p.get("selected", True)))]
    if s.empty:
        return pd.DataFrame()
    closed = set() if trades is None or trades.empty else set(zip(trades["ticker"], trades["as_of"].astype(str)))
    s = s[[(tk, str(d)) not in closed for tk, d in zip(s["ticker"], s["as_of"])]]
    latest = pd.Timestamp(signals["as_of"].max())
    held = s["as_of"].map(lambda d: int(np.busday_count(pd.Timestamp(d).date(), latest.date())))
    hold_max = s["plan"].map(lambda p: int(p.get("max_hold_days") or 10))
    s = s.assign(held=held, hold_max=hold_max)
    s = s[s["held"] < s["hold_max"]].sort_values("as_of", ascending=False)
    return s.drop_duplicates("ticker")  # one position per stock: a newer plan replaces an older one


def book_trades(trades: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(trades of plans picked for the 10-position book, trades of all other plans). Every buy plan gets a
    simulated result, but only picked ones used the account's money. Until 21 Dec 2026 this page added up all of
    them at 10% each, which showed far more profit than ten positions can make."""
    if trades.empty:
        return trades, trades
    q = trades[trades["source"] == plan.PLAN_SOURCE]
    picked = q["selected"].astype(bool) if "selected" in q else pd.Series(True, index=q.index)
    size = pd.to_numeric(q["size_pct"], errors="coerce") if "size_pct" in q else pd.Series(np.nan, index=q.index)
    q = q.assign(weight=size.fillna(0.10))
    return q[picked], q[~picked]


c = ctx()
frames = c["frames"]
signals = c.get("all_signals", c["signals"])
trades = c.get("trades")
trades = trades if trades is not None else pd.DataFrame()
book = open_positions(signals, trades)
closed, unpicked = book_trades(trades)
stat = status.statuses(frames.outcomes)

# ---- hero: how many positions are open and how the closed ones did against SPY ----------------------------------
with st.container(key="hero_book"):
    theme.hero_top(t("Paper portfolio (new version)", "พอร์ตจำลอง (เวอร์ชันใหม่)"),
                   status.badge_html(plan.PLAN_SOURCE, stat.get(plan.PLAN_SOURCE)))
    if not closed.empty:
        pnl = float((closed["ret"] * closed["weight"]).sum())
        spy = float((closed["spy_ret"] * closed["weight"]).sum())
        diff = pnl - spy
        arrow = "↑" if diff >= 0 else "↓"
        theme.hero_number(t("ahead of SPY with the same money", "ชนะ SPY ด้วยเงินเท่ากัน") if diff >= 0
                          else t("behind SPY with the same money", "แพ้ SPY ด้วยเงินเท่ากัน"),
                          f"{arrow} {diff * 100:+.2f}%", "", align="left")
        st.markdown(f'<div class="hero-meta"><span>{t("Closed trades", "เทรดที่ปิดแล้ว")} <b>{len(closed)}</b> · '
                    f'{t("portfolio", "พอร์ต")} <b>{pnl * 100:+.2f}%</b> · SPY <b>{spy * 100:+.2f}%</b></span>'
                    f'<span>{t("Open now", "ถืออยู่ตอนนี้")} <b>{len(book)}/10</b></span></div>',
                    unsafe_allow_html=True)
    else:
        theme.hero_number(t("positions open, none closed yet", "ตำแหน่งที่ถืออยู่ ยังไม่มีเทรดปิด"),
                          f"{len(book)}/10", "", align="left")
    st.markdown('<div class="hero-note">' + theme.esc(t(
        "Each position is at most 10% of a paper account, at most 30% in one sector. Fills at the next open, costs 0.1% "
        "per side. Paper only: the backtest found no edge for this source yet.",
        "แต่ละตำแหน่งใช้เงินไม่เกิน 10% ของพอร์ตจำลอง ไม่เกิน 30% ต่อกลุ่มธุรกิจ เข้าที่ราคาเปิดวันถัดไป หักค่าธรรมเนียม 0.1% "
        "ต่อขา เป็นการจำลองเท่านั้น backtest ยังไม่พบ edge ของแหล่งนี้")) + "</div>", unsafe_allow_html=True)

if book.empty and closed.empty:
    st.markdown('<div class="empty"><b>' + theme.esc(t("No positions yet", "ยังไม่มีตำแหน่ง")) + "</b>" + theme.esc(t(
        "The new version records trade plans after each weekday's daily run. Positions appear here once a plan "
        "is a buy that fits the 10-stock book.",
        "เวอร์ชันใหม่บันทึกแผนเทรดหลังรอบรันประจำวันทุกวันทำการ ตำแหน่งจะขึ้นที่นี่เมื่อมีแผน 'ซื้อ' ที่เข้าพอร์ต 10 ตัวได้"))
        + "</div>", unsafe_allow_html=True)
    st.page_link("views/today.py", label=t("See today's plans", "ดูแผนเทรดของวันนี้"), icon=":material/today:")
    st.stop()

# ---- open positions ------------------------------------------------------------------------------------------------
if not book.empty:
    tks = sorted(set(book["ticker"]))
    snap = (prices.snapshot_from_frames(frames.prices, tks) if frames.mode == "sample"
            else prices.snapshot(tks)).set_index("ticker")
    rows = []
    for r in book.itertuples():
        p = r.plan
        now = float(snap.loc[r.ticker, "price"]) if r.ticker in snap.index else float("nan")
        entry = float(p["entry"])
        lo, stop_ = float(p["target_lo"]), float(p["stop"])
        if np.isnan(now):
            where = "–"
        elif now >= lo:
            where = t("↑ at target", "↑ ถึงเป้าแล้ว")
        elif now <= stop_:
            where = t("↓ at stop", "↓ ถึง stop แล้ว")
        else:
            where = t(f"{(lo - now) / now:+.1%} to target", f"อีก {(lo - now) / now:+.1%} ถึงเป้า")
        rows.append({"ticker": r.ticker, "since": fmt_date(r.as_of), "entry": entry, "now": now,
                     "pnl": (now / entry - 1) * 100 if not np.isnan(now) else None,
                     "target": f"{lo:,.2f} – {float(p['target_hi']):,.2f}", "stop": stop_,
                     "days": f"{int(r.held)}/{int(r.hold_max)}", "where": where})
    with st.container(key="sheet_book"):
        theme.sheet_head(t("Open positions", "ตำแหน่งที่ถืออยู่"),
                         t(f"{len(book)} of 10, newest first", f"{len(book)} จาก 10 ตัว ล่าสุดอยู่บน"))
        theme.html_table(rows, [
            ("ticker", t("Stock", "หุ้น"), "text"), ("since", t("Signal day", "วันสัญญาณ"), "text"),
            ("entry", t("Entry", "เข้า"), "num"), ("now", t("Now", "ตอนนี้"), "num"),
            ("pnl", t("P&L", "กำไร"), "signed"), ("target", t("Target", "เป้า"), "text"),
            ("stop", "Stop", "num"), ("days", t("Days held", "ถือมาแล้ว (วัน)"), "text"),
            ("where", t("Where it is", "สถานะ"), "text"),
        ])
        st.caption(t("Entry is the signal-day close; the paper fill is the next open. ", "ราคาเข้าคือราคาปิดวันสัญญาณ "
                     "ส่วนการจำลองซื้อจริงใช้ราคาเปิดวันถัดไป ") + tr("not_advice"))

# ---- closed trades: running profit against SPY ---------------------------------------------------------------------
if not closed.empty:
    pal = theme.pal()
    cl = closed.copy()
    cl["exit_date"] = pd.to_datetime(cl["exit_date"])
    daily = (cl[["ret", "spy_ret"]].mul(cl["weight"], axis=0)).groupby(cl["exit_date"]).sum().sort_index()
    cum = daily.cumsum()
    with st.container(key="sheet_closed"):
        theme.sheet_head(t("Closed trades: running profit", "เทรดที่ปิดแล้ว: กำไรสะสม"),
                         t("weighted by each trade's size", "ถ่วงตามขนาดไม้จริงของแต่ละเทรด"))
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=cum.index, y=cum["ret"], mode="lines", name=t("Portfolio", "พอร์ต"),
                                 line=dict(color=pal.FOREST, width=2.4), hovertemplate="%{x|%-d %b} %{y:+.2%}<extra></extra>"))
        fig.add_trace(go.Scatter(x=cum.index, y=cum["spy_ret"], mode="lines",
                                 name=t("SPY, same money, same days", "SPY เงินเท่ากัน วันเดียวกัน"),
                                 line=dict(color=pal.SLATE, width=1.6, dash="dot"),
                                 hovertemplate="%{x|%-d %b} %{y:+.2%}<extra></extra>"))
        fig.add_hline(y=0, line=dict(color=pal.RULE))
        fig.update_layout(**theme.plotly_layout(title=""))
        fig.update_yaxes(tickformat="+.1%")
        fig.update_xaxes(tickformat="%-d %b")
        if len(cum) and (cum.index.max() - cum.index.min()).days <= 20:
            fig.update_xaxes(dtick=86400000.0)
        fig.update_layout(height=320, margin=dict(l=8, r=8, t=16, b=8),
                          legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0))
        st.plotly_chart(fig, width="stretch", theme=None, key="book_chart")
        show = cl.sort_values("exit_date", ascending=False)
        theme.html_table([{
            "ticker": r.ticker, "entry": fmt_date(r.entry_date), "exit": fmt_date(r.exit_date),
            "why": t(*EXIT_TH.get(r.exit_reason, (r.exit_reason, r.exit_reason))), "r": r.r_multiple,
            "ret": r.ret * 100, "spy": r.spy_ret * 100, "days": r.hold_days,
        } for r in show.itertuples()], [
            ("ticker", t("Stock", "หุ้น"), "text"), ("entry", t("In", "เข้า"), "text"),
            ("exit", t("Out", "ออก"), "text"), ("why", t("Why it closed", "ปิดเพราะ"), "text"),
            ("r", "R", "r"), ("ret", t("Return", "ผลตอบแทน"), "signed"), ("spy", "SPY", "signed"),
            ("days", t("Days", "วัน"), "int"),
        ])

if not unpicked.empty:
    st.caption(t(
        f"{len(unpicked)} other buy plans also closed but did not fit the 10-position book, so they are not counted "
        f"here. Their average return was {unpicked['ret'].mean():+.2%} each. See Results for all of them.",
        f"มีแผนซื้ออีก {len(unpicked)} แผนที่ปิดแล้วแต่ไม่ได้เข้าพอร์ต 10 ตัว จึงไม่นับในหน้านี้ เฉลี่ยแผนละ "
        f"{unpicked['ret'].mean():+.2%} ดูทั้งหมดได้ที่หน้าผลลัพธ์"))

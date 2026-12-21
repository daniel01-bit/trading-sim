"""Core portfolio: slow, low-cost plans next to simply holding SPY. What each plan holds now, in money;
what it earned in the backtest; and its paper record since it went live."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from app import core_data as cd
from app import theme
from app.i18n import lang, tr
from app.views.common import fmt_date


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def name(rule: str) -> str:
    r = cd.RULES[rule]
    return t(r[0], r[1])


def pct(x: float, d: int = 1) -> str:
    return f"{x * 100:.{d}f}%"


bt = cd.backtest()
targets, nav = cd.live()
main = bt["rules"][cd.MAIN]["periods"]["full"]
since = main["rule"]["start"][:4]
winners = [k for k, v in bt["rules"].items() if v["group"] == "etf" and v["more_money"]]

# ---- hero: the honest answer first ----------------------------------------------------------------------------------
with st.container(key="hero_core"):
    theme.hero_top(t("Core portfolio: hold for months, trade rarely", "พอร์ตหลัก: ถือเป็นเดือน เทรดน้อย"),
                   theme.esc(t(f"Backtest {since} to {bt['data_end'][:4]}, 0.3% cost per side",
                               f"ทดสอบย้อนหลัง {since} ถึง {bt['data_end'][:4]} หักต้นทุน 0.3% ต่อขา")))
    theme.hero_number(t("a year from simply holding SPY", "ต่อปี จากการถือ SPY เฉย ๆ"), pct(main["bench"]["cagr"]),
                      t(f"Main mix {pct(main['rule']['cagr'])} a year", f"พอร์ตผสมหลัก {pct(main['rule']['cagr'])} ต่อปี"),
                      align="left")
    st.markdown('<div class="hero-note">' + theme.esc(
        t("No ETF plan here made more money than SPY in every period tested. What they do is fall less: the main mix's "
          f"worst drop was {pct(main['rule']['max_drawdown'], 0)}, SPY's was {pct(main['bench']['max_drawdown'], 0)}.",
          "ไม่มีแผน ETF ไหนในหน้านี้ทำเงินได้มากกว่า SPY ครบทุกช่วงที่ทดสอบ สิ่งที่แผนเหล่านี้ช่วยคือขาดทุนน้อยลงตอนตลาดแย่: "
          f"พอร์ตผสมหลักเคยลงลึกสุด {pct(main['rule']['max_drawdown'], 0)} ส่วน SPY เคยลงลึกสุด {pct(main['bench']['max_drawdown'], 0)}")
        if not winners else
        t("Made more money than SPY in every period: ", "ทำเงินได้มากกว่า SPY ครบทุกช่วง: ") + ", ".join(map(name, winners)))
        + "</div>", unsafe_allow_html=True)

# ---- what to hold now -----------------------------------------------------------------------------------------------
order = list(cd.RULES)
with st.container(key="sheet_core_now"):
    theme.sheet_head(t("What each plan holds now", "ตอนนี้แต่ละแผนถืออะไร"),
                     fmt_date(targets["as_of"].max(), year=True) if len(targets) else "")
    a, b = st.columns([3, 2])
    rule = a.selectbox(t("Plan", "แผน"), order, index=order.index(cd.MAIN), format_func=name, key="core_rule")
    amount = b.number_input(t("Money to split (any currency)", "เงินที่จะแบ่ง (สกุลใดก็ได้)"), min_value=0, value=100_000,
                            step=10_000, key="core_amount")
    st.caption(t(cd.RULES[rule][2], cd.RULES[rule][3]))
    mine = targets[targets["rule"] == rule]
    if mine.empty and rule != cd.SPY_HOLD:
        st.markdown('<div class="empty"><b>' + theme.esc(t("Holdings appear after the next daily run",
                    "รายการถือครองจะขึ้นหลังรอบรันประจำวันถัดไป")) + "</b>" + theme.esc(t(
                        "The daily run on weekday nights records what each plan holds.",
                        "รอบรันทุกคืนวันทำการจะบันทึกว่าแต่ละแผนถืออะไร")) + "</div>", unsafe_allow_html=True)
    else:
        weights = {"SPY": 1.0} if mine.empty else mine.iloc[-1]["weights"]
        rows = []
        for k, w, money in cd.allocation(weights, float(amount)):
            what = (t("Cash or T-bills", "เงินสดหรือตั๋วเงินคลังสหรัฐฯ") if k == "CASH"
                    else t(*cd.ASSETS[k]) if k in cd.ASSETS else t("Stock", "หุ้น"))
            rows.append({"asset": t("Cash", "เงินสด") if k == "CASH" else k, "what": what, "w": f"{w:.1%}", "money": money})
        theme.html_table(rows, [("asset", t("Hold", "ถือ"), "text"), ("w", t("Share", "สัดส่วน"), "text"),
                                ("money", t("Money", "จำนวนเงิน"), "num"), ("what", t("What it is", "คืออะไร"), "text")])
        if len(mine) and rule != cd.SPY_HOLD:
            st.caption(t(f"Last changed on {fmt_date(mine.iloc[-1]['decided_on'])}. ",
                         f"แผนปรับครั้งล่าสุดวันที่ {fmt_date(mine.iloc[-1]['decided_on'])} ") + tr("not_advice"))
        else:
            st.caption(tr("not_advice"))

# ---- how it did -----------------------------------------------------------------------------------------------------
if rule != cd.SPY_HOLD:
    info = bt["rules"][rule]
    full = info["periods"]["full"]
    bench = cd.bench_of(rule)
    bname = "SPY" if bench == "SPY" else t("all 70 stocks equally", "หุ้นทั้ง 70 ตัวเท่ากัน")
    pal = theme.pal()
    with st.container(key="sheet_core_growth"):
        theme.sheet_head(t(f"{name(rule)} against {bname}", f"{name(rule)} เทียบกับ {bname}"),
                         t("growth of 1, costs included", "เงิน 1 บาทโตเป็นเท่าไร หักต้นทุนแล้ว"))
        r, x = full["rule"], full["bench"]
        theme.stats([
            theme.stat(t("Return a year", "ผลตอบแทนต่อปี"), pct(r["cagr"]), f"{bname} {pct(x['cagr'])}"),
            theme.stat(t("Worst drop", "เคยลงลึกสุด"), pct(r["max_drawdown"], 0), f"{bname} {pct(x['max_drawdown'], 0)}"),
            theme.stat(t("Return per unit of risk", "ผลตอบแทนต่อความเสี่ยง"), f"{r['sharpe']:.2f}", f"{bname} {x['sharpe']:.2f}"),
            theme.stat(t("Traded per year", "ซื้อขายต่อปี"), f"{info['turnover']:.1f}x", t("of the portfolio", "เท่าของพอร์ต")),
        ])
        start = bt["curves"][rule]["start"]
        fig = go.Figure()
        for key, label, col, dash, width in ((rule, name(rule), pal.FOREST, "solid", 2.2), (bench, bname, pal.SLATE, "dot", 1.8)):
            s = cd.curve(key, start)
            fig.add_trace(go.Scatter(x=s.index, y=s, mode="lines", name=label, line=dict(color=col, width=width, dash=dash),
                                     hovertemplate="%{y:.2f}x"))
        fig.update_layout(**theme.plotly_layout(title=""))
        fig.update_yaxes(type="log", ticksuffix="x", tickvals=[0.5, 1, 2, 5, 10, 20, 50])
        fig.update_xaxes(hoverformat="%b %Y")
        fig.update_layout(height=340, hovermode="x unified", margin=dict(l=8, r=8, t=16, b=8),
                          legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0))
        st.plotly_chart(fig, width="stretch", theme=None, key="core_growth")
        if info["group"] == "stocks":
            st.caption(t("Read with care: the 70 stocks were picked in 2026 because they are known winners today, so any plan "
                         "built from them looks better in the past than it could have been.",
                         "อ่านอย่างระวัง: หุ้น 70 ตัวนี้เลือกในปี 2026 จากตัวที่รู้แล้วว่ารอดและโต แผนที่ใช้หุ้นชุดนี้จึงดูดีเกินจริงในอดีต"))

# ---- all plans ------------------------------------------------------------------------------------------------------
with st.container(key="sheet_core_all"):
    theme.sheet_head(t("Every plan, winners and losers", "ทุกแผน ทั้งที่ดีและไม่ดี"),
                     t("ETF plans against SPY, stock plans against the 70 stocks", "แผน ETF เทียบ SPY แผนหุ้นเทียบหุ้น 70 ตัว"))
    rows = []
    for k, v in bt["rules"].items():
        f, p17, p22 = (v["periods"][p] for p in ("full", "2017-on", "2022-on"))
        verdict = (t("Proven", "พิสูจน์แล้ว") if v["proven"] else t("Riskier", "ได้มากกว่า เสี่ยงกว่า") if v["more_money"]
                   else t("Not better", "ยังไม่ดีกว่า"))
        rows.append({"n": name(k), "from": f["rule"]["start"][:4],
                     "full": f"{pct(f['rule']['cagr'])} / {pct(f['bench']['cagr'])}",
                     "p17": f"{pct(p17['rule']['cagr'])} / {pct(p17['bench']['cagr'])}",
                     "p22": f"{pct(p22['rule']['cagr'])} / {pct(p22['bench']['cagr'])}",
                     "dd": f"{pct(f['rule']['max_drawdown'], 0)} / {pct(f['bench']['max_drawdown'], 0)}", "v": verdict})
    theme.html_table(rows, [
        ("n", t("Plan", "แผน"), "text"), ("v", t("Verdict", "ผลตัดสิน"), "text"),
        ("full", t("A year, all data", "ต่อปี ทั้งหมด"), "text"),
        ("p17", t("Since 2017", "ตั้งแต่ 2017"), "text"), ("p22", t("Since 2022", "ตั้งแต่ 2022"), "text"),
        ("dd", t("Worst drop", "ลงลึกสุด"), "text"), ("from", t("Data from", "ข้อมูลตั้งแต่"), "text"),
    ])
    st.caption(t("Each pair reads plan / benchmark. All eight rules were written down before the first test, and none was changed after it.",
                 "ตัวเลขคู่อ่านว่า แผน / ตัวเทียบ กติกาทั้ง 8 แผนเขียนล็อกไว้ก่อนทดสอบครั้งแรก และไม่ได้แก้หลังเห็นผล"))

# ---- the live paper record ------------------------------------------------------------------------------------------
with st.container(key="sheet_core_live"):
    theme.sheet_head(t("Paper record since it went live", "ผลจำลองตั้งแต่เริ่มบันทึกจริง"),
                     fmt_date(nav.index[0].date(), year=True) if len(nav) else "")
    if nav.empty:
        st.caption(t("Starts one session after the first daily run that records these plans.",
                     "เริ่มนับหนึ่งวันทำการหลังรอบรันแรกที่บันทึกแผนเหล่านี้"))
    else:
        last = nav.ffill().iloc[-1]
        theme.html_table([{"n": name(k), "ret": (float(last[k]) - 1) * 100} for k in order if k in last.index],
                         [("n", t("Plan", "แผน"), "text"), ("ret", t("Since the start", "ตั้งแต่เริ่ม"), "signed")])
        st.caption(t(f"{len(nav)} sessions so far. A plan that trades once a month needs years, not weeks, to judge.",
                     f"บันทึกมาแล้ว {len(nav)} วันทำการ แผนที่ปรับเดือนละครั้งต้องดูเป็นปี ไม่ใช่เป็นสัปดาห์"))

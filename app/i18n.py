"""Thai / English labels. The language lives in st.session_state["lang"]."""

from __future__ import annotations

import streamlit as st

STRINGS: dict[str, tuple[str, str]] = {
    # nav + sidebar
    "nav_today": ("Today", "วันนี้"),
    "nav_council": ("Council", "Council"),
    "nav_quant": ("Quant", "Quant"),
    "nav_scoreboard": ("Scoreboard", "Scoreboard"),
    "nav_setup": ("API keys & brokers", "คู่มือ API key / กระดานเทรด"),
    "setup_title": ("Connect API keys & trading accounts", "คู่มือเชื่อม API key และกระดานเทรด"),
    "setup_status": ("Status on this server", "สถานะบนเครื่องที่รันแอปนี้"),
    "theme_hint": ("Dark mode: ⋮ menu (top right) → Settings → Theme", "Dark mode: เมนู ⋮ มุมขวาบน → Settings → Theme"),
    "brand_sub": ("News council + quant, one forward ledger", "สภา AI จากข่าว + quant บน ledger เดียว"),
    "filters": ("Filters", "ตัวกรอง"),
    "date_range": ("Date range", "ช่วงวันที่"),
    "tickers": ("Tickers", "หุ้น"),
    "sources": ("Signal sources", "แหล่งสัญญาณ"),
    "language": ("Language", "ภาษา"),
    "sample_mode": (
        "Sample data: no ledger found yet (data/ledger.db, TRADING_SIM_LEDGER, or the collected-data branch).",
        "ข้อมูลตัวอย่าง: ยังไม่พบ ledger (data/ledger.db, TRADING_SIM_LEDGER หรือ branch collected-data)",
    ),
    "ledger_mode": ("Ledger", "Ledger"),
    "no_data": ("No signals match the filters.", "ไม่มีสัญญาณตรงกับตัวกรอง"),
    "no_detail": ("No detail recorded for this signal.", "สัญญาณนี้ไม่มีรายละเอียดบันทึกไว้"),
    # sources / directions
    "council": ("Council", "Council"),
    "quant": ("Quant", "Quant"),
    "combined": ("Combined", "รวม"),
    "up": ("UP", "ขึ้น"),
    "down": ("DOWN", "ลง"),
    "flat": ("FLAT", "ทรงตัว"),
    # today
    "today_title": ("Today's signals", "สัญญาณวันนี้"),
    "as_of": ("As of", "ณ วันที่"),
    "kpi_today": ("Signals on date", "สัญญาณวันนี้"),
    "kpi_pending": ("Awaiting T+5", "รอปิดผล T+5"),
    "kpi_scored": ("Scored (min source)", "ปิดผลแล้ว (แหล่งที่น้อยสุด)"),
    "kpi_disagree": ("Council vs quant disagree", "Council กับ Quant เห็นต่าง"),
    "ticker": ("Ticker", "หุ้น"),
    "disagree_note": (
        "Highlighted rows: council and quant point in opposite directions.",
        "แถวที่ไฮไลต์: council กับ quant ชี้คนละทาง",
    ),
    "price_chart": ("Price chart with signals", "กราฟราคาพร้อมจุดสัญญาณ"),
    "no_prices": ("Price data unavailable for this ticker.", "ไม่มีข้อมูลราคาของหุ้นนี้"),
    # council
    "council_title": ("Council detail", "รายละเอียด Council"),
    "pick_signal": ("Signal", "สัญญาณ"),
    "votes": ("Persona votes", "ผลโหวตของแต่ละ persona"),
    "headlines": ("Headlines that passed Gate 5", "ข่าวที่ผ่าน Gate 5"),
    "summary": ("Debate summary", "สรุป debate"),
    "history": ("History", "ประวัติ"),
    # quant
    "quant_title": ("Quant detail", "รายละเอียด Quant"),
    "strategy": ("Strategy", "กลยุทธ์"),
    "regime": ("Regime", "Regime"),
    "strategy_probs": ("Strategy probabilities", "ความน่าจะเป็นของแต่ละกลยุทธ์"),
    "direction": ("Direction", "ทิศทาง"),
    "equity_title": ("Paper equity", "Equity จำลอง"),
    "equity": ("Paper equity from scored signals (vs SPY, after 0.1% cost)",
               "Equity จำลองจากสัญญาณที่ปิดผลแล้ว (เทียบ SPY หลังหักค่าธรรมเนียม 0.1%)"),
    # scoreboard
    "sb_title": ("Scoreboard: is there an edge?", "Scoreboard: มี edge ไหม"),
    "sb_criteria": (
        "Pass needs Brier ≤ 0.24, hit-rate > 55% and mean excess > 0, at n ≥ 30. Fixed before any results.",
        "ผ่านต้องได้ Brier ≤ 0.24, hit-rate > 55% และ excess เฉลี่ย > 0 ที่ n ≥ 30 เกณฑ์ตั้งไว้ก่อนเห็นผล",
    ),
    "too_early": ("Too early to conclude", "ยังเร็วเกินไปที่จะสรุป"),
    "pass": ("Pass", "ผ่าน"),
    "fail": ("No edge", "ไม่พบ edge"),
    "n": ("n scored", "n ที่ปิดผล"),
    "brier": ("Brier", "Brier"),
    "hit_rate": ("Hit-rate", "Hit-rate"),
    "mean_excess": ("Mean excess vs SPY", "Excess เฉลี่ยเทียบ SPY"),
    "brier_over_time": ("Cumulative Brier (lower is better, 0.25 = coin flip)",
                        "Brier สะสม (ยิ่งต่ำยิ่งดี 0.25 = เดาเหรียญ)"),
    "calibration": ("Calibration: predicted vs actual up-rate", "Calibration: ความน่าจะเป็นที่ทำนาย เทียบกับที่ขึ้นจริง"),
    "cum_excess": ("Cumulative excess return vs SPY", "Excess return สะสมเทียบ SPY"),
    "predicted": ("Predicted prob_up", "prob_up ที่ทำนาย"),
    "actual": ("Actual up-rate", "สัดส่วนที่ขึ้นจริง"),
    "perfect": ("Perfect calibration", "แม่นพอดี"),
    "no_outcomes": ("No scored signals yet. Outcomes appear 5 trading days after a signal.",
                    "ยังไม่มีสัญญาณที่ปิดผล ผลจะออกหลังสัญญาณ 5 วันทำการ"),
}


def lang() -> str:
    return st.session_state.get("lang", "th")


def tr(key: str) -> str:
    en, th = STRINGS.get(key, (key, key))
    return th if lang() == "th" else en

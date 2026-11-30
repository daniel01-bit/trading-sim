"""Thai / English labels. The language lives in st.session_state["lang"]."""

from __future__ import annotations

import streamlit as st

STRINGS: dict[str, tuple[str, str]] = {
    # nav + sidebar
    "nav_today": ("Today", "วันนี้"),
    "nav_council": ("Council", "Council"),
    "nav_quant": ("Quant", "Quant"),
    "nav_scoreboard": ("Scoreboard", "Scoreboard"),
    "nav_run": ("Run council", "รัน Council"),
    "nav_setup": ("API keys & brokers", "คู่มือ API key"),
    "last_data": ("Latest data", "ข้อมูลล่าสุด"),
    "next_run": ("Next run", "รอบถัดไป"),
    "signals_word": ("signals", "สัญญาณ"),
    "scored_progress": ("Scored", "ปิดผลแล้ว"),
    "per_day": ("Signals per day", "จำนวนสัญญาณต่อวัน"),
    "by_conviction": ("Sorted by conviction", "เรียงตามความมั่นใจ"),
    "show_sources": ("Show on chart", "แสดงบนกราฟ"),
    "disagree_tag": ("council vs quant disagree", "council กับ quant เห็นต่าง"),
    "verdict_early": ("Too early to call", "ยังเร็วเกินไปที่จะสรุป"),
    "verdict_none": ("No edge yet", "ยังไม่พบ edge"),
    "verdict_edge": ("Edge found", "พบ edge"),
    "lowest_n": ("lowest n", "n ต่ำสุด"),
    "scored_per_day": ("Scored signals per day", "สัญญาณที่ปิดผลต่อวัน"),
    "sources_title": ("By source", "แยกตามแหล่งสัญญาณ"),
    "details_charts": ("Detailed charts", "ดูกราฟรายละเอียด"),
    "read_reasons": ("Read full reasoning", "อ่านเหตุผลเต็ม"),
    "council_prob": ("Council prob_up", "ความน่าจะเป็นขึ้น (council)"),
    "quant_prob": ("Quant prob_up", "ความน่าจะเป็นขึ้น (quant)"),
    "all_tickers": ("All tickers", "หุ้นทั้งหมด"),
    "date": ("Date", "วันที่"),
    "random": ("Random", "สุ่ม"),
    "always_up": ("Always up", "ทายขึ้นตลอด"),
    "baselines_title": ("Baselines to beat", "Baseline ที่ต้องชนะ"),
    "baselines_aside": ("Same tickers and dates", "เทียบบนหุ้นและวันเดียวกัน"),
    "baseline_sub": ("Reference only, not a strategy", "ใช้เป็นเส้นอ้างอิง ไม่ใช่กลยุทธ์"),
    "beats_baselines": ("Brier < baselines", "Brier ดีกว่า baseline"),
    "tokens": ("tokens", "token"),
    "llm_calls": ("LLM calls", "เรียก LLM"),
    "show_all": ("Show all", "แสดงทั้งหมด"),
    "up_share": ("up", "ชี้ขึ้น"),
    "up_share_title": ("Share of signals pointing up, per day", "สัดส่วนสัญญาณที่ชี้ขึ้นในแต่ละวัน"),
    "progress_sub": ("Results are called at 30 scored signals per source", "จะสรุปผลเมื่อแต่ละแหล่งมีสัญญาณปิดผลครบ 30"),
    "setup_title": ("Connect API keys & trading accounts", "คู่มือเชื่อม API key และกระดานเทรด"),
    "setup_status": ("Status on this server", "สถานะบนเครื่องที่รันแอปนี้"),
    "theme_hint": ("Dark mode: ⋮ (top right) → Settings", "Dark mode: ⋮ มุมขวาบน → Settings"),
    "brand_sub": ("News council + quant, one forward ledger", "สภา AI จากข่าว + quant บน ledger เดียว"),
    "filters": ("Filters", "ตัวกรอง"),
    "date_range": ("Date range", "ช่วงวันที่"),
    "tickers": ("Tickers", "หุ้น"),
    "sources": ("Signal sources", "แหล่งสัญญาณ"),
    "language": ("Language", "ภาษา"),
    "sample_mode": (
        "Sample data: no ledger found yet.",
        "ข้อมูลตัวอย่าง: ยังไม่พบ ledger",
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
    "sb_title": ("Is there an edge?", "มี edge หรือยัง"),
    "sb_criteria": ("Criteria fixed before any results", "เกณฑ์ตั้งไว้ก่อนเห็นผล"),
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

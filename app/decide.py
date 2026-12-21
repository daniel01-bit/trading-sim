"""Helpers that turn the day's signals into plain decisions: one "what to do today" sentence for the board, a
before-you-buy checklist and money-at-risk figures for one stock's plan, and a short glossary. Pure functions, so
the wording can be tested without Streamlit."""

from __future__ import annotations

import math

from app.i18n import lang

GLOSSARY = [
    (("Signal", "สัญญาณ"), ("What a source says about a stock today, e.g. buy or out of trend.",
                            "สิ่งที่แหล่งหนึ่งบอกเกี่ยวกับหุ้นวันนี้ เช่น ซื้อ หรือ นอกเทรนด์")),
    (("Source", "แหล่งสัญญาณ"), ("One way of making signals: Quant (price maths), Council (AI reading news), "
                                "Combined (both).", "วิธีหนึ่งในการสร้างสัญญาณ: Quant (คำนวณจากราคา) "
                                "Council (AI อ่านข่าว) รวม (ทั้งสองอย่าง)")),
    (("Chance", "โอกาส"), ("How likely the source thinks the stock rises over the next 5 trading days. "
                          "50% means it has no view.", "แหล่งนั้นคิดว่าหุ้นจะขึ้นใน 5 วันทำการข้างหน้าแค่ไหน "
                          "50% แปลว่าไม่มีความเห็น")),
    (("Edge", "Edge"), ("Proof that a source beats guessing and simply holding SPY, judged by rules set "
                        "before the results came in.", "หลักฐานว่าแหล่งนั้นทำได้ดีกว่าการเดาและการถือ SPY "
                        "เฉยๆ ตัดสินด้วยเกณฑ์ที่ตั้งไว้ก่อนเห็นผล")),
    (("Trust label", "ป้ายความน่าเชื่อถือ"), ("Proven = has an edge. No edge found = tested, not better than "
                                               "guessing. Too early = fewer than 30 scored signals.",
                                               "พิสูจน์แล้ว = มี edge · ไม่พบ edge = ทดสอบแล้วไม่ดีกว่าการเดา · "
                                               "เร็วไป = ผลที่ตรวจแล้วยังไม่ถึง 30 ครั้ง")),
    (("Trade plan", "แผนเทรด"), ("Entry, target, stop and the longest hold for one buy.",
                                "ราคาเข้า เป้า stop และเวลาถือนานสุด ของการซื้อหนึ่งครั้ง")),
    (("Entry", "ราคาเข้า"), ("The signal day's close; the paper trade buys at the next open.",
                            "ราคาปิดวันสัญญาณ การเทรดจำลองซื้อที่ราคาเปิดวันถัดไป")),
    (("Target P50 / P75", "เป้า P50 / P75"), ("How far similar past buys rose at best: half reached P50, a "
                                              "quarter reached P75.", "จุดสูงสุดที่การซื้อแบบเดียวกันในอดีตไปถึง: "
                                              "ครึ่งหนึ่งไปถึง P50 หนึ่งในสี่ไปถึง P75")),
    (("Stop", "Stop"), ("The price where the plan sells to cap the loss.", "ราคาที่แผนขายทิ้งเพื่อจำกัดการขาดทุน")),
    (("R", "R"), ("Profit measured in units of risk: 1 R is the distance from entry to stop. +2 R = made twice "
                  "what was risked.", "กำไรวัดเป็นหน่วยของความเสี่ยง 1 R คือระยะจากราคาเข้าถึง stop "
                  "+2 R = ได้กำไร 2 เท่าของที่ยอมเสี่ยง")),
    (("Reward : risk", "กำไร : เสี่ยง"), ("Distance to the P50 target divided by distance to the stop. Above 1 "
                                         "means more to gain than to lose.", "ระยะถึงเป้า P50 หารด้วยระยะถึง stop "
                                         "มากกว่า 1 แปลว่าได้มากกว่าเสีย")),
    (("10-stock book", "พอร์ต 10 ตัว"), ("The paper portfolio: at most 10 stocks, 10% each, at most 30% in one "
                                         "sector.", "พอร์ตจำลอง ถือไม่เกิน 10 ตัว ตัวละ 10% และไม่เกิน 30% ต่อ "
                                         "กลุ่มธุรกิจ")),
    (("SPY", "SPY"), ("A fund that tracks the S&P 500. The bar every source has to beat.",
                      "กองทุนที่วิ่งตามดัชนี S&P 500 เป็นเกณฑ์ที่ทุกแหล่งต้องชนะ")),
]


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def glossary_html() -> str:
    import html
    items = "".join(f"<dt>{html.escape(t(*k))}</dt><dd>{html.escape(t(*v))}</dd>" for k, v in GLOSSARY)
    return f'<dl class="gloss">{items}</dl>'


def today_line(vocab: str, counts: dict[str, list[str]], proven: bool) -> str:
    """One sentence: what, if anything, the board asks you to do today."""
    def few(tks: list[str]) -> str:
        return ", ".join(tks[:3]) + (t(f" and {len(tks) - 3} more", f" และอีก {len(tks) - 3} ตัว") if len(tks) > 3 else "")

    if vocab == "plan":
        book, full = counts.get("BOOK", []), counts.get("BUYX", [])
        if book:
            s = t(f"{len(book)} new buy for the 10-stock book: {few(book)}. Set the stop from its plan.",
                  f"มีตัวใหม่เข้าพอร์ต 10 ตัว {len(book)} ตัว: {few(book)} ตั้ง stop ตามแผน")
        elif full:
            s = t(f"Nothing new to buy: {len(full)} stocks pass the rules but the book is full or the sector is "
                  "at its limit. Keep the stocks you hold and follow their plans.",
                  f"ไม่มีตัวใหม่ต้องซื้อ: ผ่านเกณฑ์ {len(full)} ตัว แต่พอร์ตเต็มหรือเกินเพดาน sector "
                  "ถือตัวเดิมและทำตามแผนของมัน")
        else:
            s = t("Nothing to buy today: no stock meets the entry rules.", "วันนี้ไม่มีอะไรต้องซื้อ ไม่มีตัวไหนผ่านเกณฑ์เข้า")
    elif vocab == "trend":
        inn, out = counts.get("IN", []), counts.get("OUT", [])
        s = t(f"Trend view, not a daily trade call: {len(inn)} in trend ({few(inn)}), {len(out)} out of trend.",
              f"มุมมองเทรนด์ ไม่ใช่สัญญาณซื้อขายรายวัน: อยู่ในเทรนด์ {len(inn)} ตัว ({few(inn)}) "
              f"นอกเทรนด์ {len(out)} ตัว") if inn else t(
            f"No stock is in a full uptrend today; {len(out)} are out of trend.",
            f"วันนี้ไม่มีตัวที่อยู่ในเทรนด์ขาขึ้นเต็มตัว นอกเทรนด์ {len(out)} ตัว")
    else:
        buy, sell = counts.get("BUY", []), counts.get("SELL", [])
        if buy or sell:
            parts = []
            if buy:
                parts.append(t(f"buy {len(buy)} ({few(buy)})", f"ซื้อ {len(buy)} ตัว ({few(buy)})"))
            if sell:
                parts.append(t(f"sell {len(sell)} ({few(sell)})", f"ขาย {len(sell)} ตัว ({few(sell)})"))
            s = t("Today: ", "วันนี้: ") + t("; ", " · ").join(parts)
        else:
            s = t("No strong call today: everything is hold or wait.", "วันนี้ไม่มีสัญญาณชัด ทุกตัวเป็น ถือ หรือ รอ")
    if not proven:
        s += t(" (source not proven, paper trade only)", " (แหล่งนี้ยังไม่พิสูจน์ ใช้เทรดจำลองเท่านั้น)")
    return s


def checklist(p: dict, proven: bool, agree: int, others: int) -> list[tuple[bool | None, str]]:
    """Before-you-buy checks for one plan: (passed, text). None = not applicable."""
    from app.plan import FLAG_LABELS, levels  # local: plan imports streamlit-bound theme
    lv = levels(p)
    buy = p.get("action") == "buy"
    flags = list(p.get("risk_flags") or [])
    rr = lv["rr"]
    out = [
        (buy, t("The plan says buy", "แผนบอกว่า ซื้อ")),
        (bool(p.get("selected", buy)) if buy else None,
         t("It fits the 10-stock book", "อยู่ในพอร์ต 10 ตัว (ไม่เต็ม ไม่เกินเพดาน sector)")),
        (None if math.isnan(rr) else rr >= 1.0,
         t(f"More to gain than to lose (reward : risk {rr:.1f})", f"ได้มากกว่าเสีย (กำไร : เสี่ยง {rr:.1f})")
         if not math.isnan(rr) else t("Reward : risk unknown", "ไม่ทราบ กำไร : เสี่ยง")),
        (not flags, t("No risk flag", "ไม่มีธงเตือนความเสี่ยง") if not flags else
         t("Risk flags: ", "ธงเตือน: ") + ", ".join(t(*FLAG_LABELS.get(f, (f, f))) for f in flags)),
        (None if not others else agree * 2 >= others,
         t(f"Other sources agree: {agree} of {others}", f"แหล่งอื่นเห็นด้วย {agree} จาก {others}")),
        (proven, t("This source has a proven edge", "แหล่งนี้พิสูจน์ edge แล้ว")),
    ]
    return out


def money(p: dict, amount: float) -> dict[str, float]:
    """What `amount` put into this plan makes or loses at the stop and at each target (before costs)."""
    from app.plan import levels
    lv = levels(p)
    return {"stop": amount * lv["stop_pct"], "p50": amount * lv["lo_pct"], "p75": amount * lv["hi_pct"]}

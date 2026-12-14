"""Words for what a signal says, used on every page.

Advice sources (council, combined, combined_v2) say Buy / Hold / Wait / Sell. The original quant is a trend
follower: its number is how much of the stock the strategy holds, so it says In trend / Partly / Out of trend, not
Buy / Sell. quant_5d carries a trade plan: Buy (in the 10-stock book) / Buy, book full / No buy.

Below: one vocabulary for what to do, used on every page: Buy / Hold / Wait / Sell (ซื้อ / ถือ / รอ / ขาย).

Every source goes through `decide`, so the same signal gets the same word everywhere. The council rule
(council_run.recommend) is the reference; quant has no meaningful confidence (its prob is the strategy's
exposure, 0.25 none to 0.75 full), so it skips the confidence and agreement checks.
"""

from __future__ import annotations

from app import council_run as cr
from app.i18n import lang

ORDER = ["BUY", "HOLD", "SELL", "WAIT"]  # order on the page: things to act on first, "nothing to do" last

# code -> (en, th, meaning en, meaning th, kind, arrow). kind picks the colour: up green, down red, hold steel,
# warn brass, flat grey. Green and red only ever mean up and down, and always come with an arrow.
CODES = {
    "BUY": ("Buy", "ซื้อ", "Clear signal up", "สัญญาณขึ้นชัด", "up", "↑"),
    "HOLD": ("Hold", "ถือ", "Leaning, keep what you have", "เอียงแต่ไม่แรง ถือของเดิม ไม่เพิ่ม", "hold", "→"),
    "WAIT": ("Wait", "รอ", "Unclear, do nothing new", "ยังไม่ชัด ยังไม่ต้องทำอะไร", "warn", "·"),
    "SELL": ("Sell", "ขาย", "Clear signal down: sell or stay out", "สัญญาณลงชัด ขายหรืออย่าเพิ่งซื้อ", "down", "↓"),
    "IN": ("In trend", "อยู่ในเทรนด์", "The trend strategy is fully invested", "กลยุทธ์ตามเทรนด์ถือเต็ม", "up", "↑"),
    "PART": ("Partly", "ถือบางส่วน", "The trend strategy holds part", "กลยุทธ์ตามเทรนด์ถือบางส่วน", "hold", "→"),
    "OUT": ("Out of trend", "นอกเทรนด์", "Not in an uptrend: the strategy holds none (not a sell call)",
            "ไม่อยู่ในขาขึ้น กลยุทธ์ไม่ถือ (ไม่ได้แปลว่าให้ขาย)", "flat", "↓"),
    "BOOK": ("Buy, in the book", "ซื้อ (เข้าพอร์ต)", "A trade plan that made the 10-stock book",
             "มีแผนเทรด และได้เข้าพอร์ต 10 ตัว", "up", "↑"),
    "BUYX": ("Buy, book full", "ซื้อได้ แต่พอร์ตเต็ม", "A valid plan that did not fit the 10-stock book",
             "แผนผ่านเกณฑ์ แต่พอร์ตเต็มหรือเกินเพดาน sector", "hold", "→"),
    "PASS": ("No buy", "ไม่ซื้อ", "No entry today", "วันนี้ไม่เข้า", "flat", "·"),
}
VOCAB = {"advice": ["BUY", "HOLD", "WAIT", "SELL"], "trend": ["IN", "PART", "OUT"], "plan": ["BOOK", "BUYX", "PASS"]}


def vocab_of(source: str) -> str:
    return {"quant": "trend", "quant_5d": "plan"}.get(source, "advice")


def classify(source: str, prob_up: float, confidence: float = 1.0, votes: list | None = None,
             meta: dict | None = None) -> str:
    """One code from CODES for any signal."""
    v = vocab_of(source)
    if v == "trend":
        return "IN" if prob_up >= 0.74 else ("OUT" if prob_up <= 0.26 else "PART")
    if v == "plan":
        p = (meta or {}).get("plan") or {}
        if p.get("action") != "buy":
            return "PASS"
        return "BOOK" if p.get("selected", True) else "BUYX"
    return cr.recommend(prob_up, confidence, votes)[0]


def kind(code: str) -> str:
    return CODES.get(code, ("", "", "", "", "flat", ""))[4]


def arrow(code: str) -> str:
    return CODES.get(code, ("", "", "", "", "flat", ""))[5]

WHY = {
    "strong_up": ("Most signs point up", "ส่วนใหญ่ชี้ขึ้น"),
    "strong_down": ("Most signs point down", "ส่วนใหญ่ชี้ลง"),
    "lean": ("Leaning, not strong", "เอียงแต่ยังไม่แรง"),
    "low_conf": ("Low confidence", "ความมั่นใจต่ำ"),
    "split": ("The council is split", "council เสียงแตก"),
    "quant_full": ("Quant strategy fully invested", "กลยุทธ์ Quant ถือเต็ม"),
    "quant_none": ("Quant strategy holds none", "กลยุทธ์ Quant ไม่ถือ"),
    "quant_half": ("Quant strategy half invested", "กลยุทธ์ Quant ถือครึ่งเดียว"),
}


def _t(pair: tuple[str, str]) -> str:
    return pair[1] if lang() == "th" else pair[0]


def label(action: str) -> str:
    c = CODES.get(action)
    return _t((c[0], c[1])) if c else action


def meaning(action: str) -> str:
    c = CODES.get(action)
    return _t((c[2], c[3])) if c else ""


def why(code: str) -> str:
    if code.startswith("quant_w"):  # quant_w80 = the strategy holds 80% of a full position
        w = code[len("quant_w"):]
        return _t((f"Quant strategy holds {w}%", f"กลยุทธ์ Quant ถือ {w}%"))
    return _t(WHY.get(code, (code, code)))


def decide(source: str, prob_up: float, confidence: float = 1.0, votes: list | None = None) -> tuple[str, str]:
    """(action, reason code) for any source."""
    if source == "quant":
        w = max(0.0, min(1.0, (prob_up - 0.25) / 0.5))
        code = "quant_full" if w >= 0.98 else ("quant_none" if w <= 0.02 else f"quant_w{w * 100:.0f}")
        if prob_up >= cr.BUY_AT:
            return "BUY", code
        if prob_up <= cr.SELL_AT:
            return "SELL", code
        return "HOLD", code
    return cr.recommend(prob_up, confidence, votes)


def chip(action: str, prob: float | None = None) -> str:
    """Text for an action chip with its arrow: '↑ Buy 0.75' / '↑ ซื้อ 0.75'."""
    a = arrow(action)
    return (f"{a} " if a and a != "·" else "") + label(action) + (f" {prob:.2f}" if prob is not None else "")


# short words for tight rows (the screener); the full label and its meaning stay on filters and the board
SHORT = {"IN": ("In trend", "ในเทรนด์"), "PART": ("Partly", "บางส่วน"), "OUT": ("Out", "นอกเทรนด์"),
         "BOOK": ("Buy", "ซื้อ"), "BUYX": ("Book full", "พอร์ตเต็ม"), "PASS": ("No buy", "ไม่ซื้อ")}


def short_chip(code: str) -> str:
    """'↑ ซื้อ': arrow plus a short word; falls back to the full chip for codes without one."""
    if code not in SHORT:
        return chip(code)
    from app.i18n import lang
    en, th = SHORT[code]
    a = arrow(code)
    return (f"{a} " if a and a != "·" else "") + (th if lang() == "th" else en)

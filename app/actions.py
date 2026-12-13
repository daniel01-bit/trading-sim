"""One vocabulary for what to do, used on every page: Buy / Hold / Wait / Sell (ซื้อ / ถือ / รอ / ขาย).

Every source goes through `decide`, so the same signal gets the same word everywhere. The council rule
(council_run.recommend) is the reference; quant has no meaningful confidence (its prob is the strategy's
exposure, 0.25 none to 0.75 full), so it skips the confidence and agreement checks.
"""

from __future__ import annotations

from app import council_run as cr
from app.i18n import lang

ORDER = ["BUY", "HOLD", "SELL", "WAIT"]  # order on the page: things to act on first, "nothing to do" last

LABEL = {"BUY": ("Buy", "ซื้อ"), "HOLD": ("Hold", "ถือ"), "WAIT": ("Wait", "รอ"), "SELL": ("Sell", "ขาย")}
MEANING = {
    "BUY": ("Clear signal up", "สัญญาณขึ้นชัด"),
    "HOLD": ("Leaning, keep what you have", "เอียงแต่ไม่แรง ถือของเดิม ไม่เพิ่ม"),
    "WAIT": ("Unclear, do nothing new", "ยังไม่ชัด ยังไม่ต้องทำอะไร"),
    "SELL": ("Clear signal down: sell or stay out", "สัญญาณลงชัด ขายหรืออย่าเพิ่งซื้อ"),
}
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
    return _t(LABEL.get(action, (action, action)))


def meaning(action: str) -> str:
    return _t(MEANING.get(action, ("", "")))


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
    """Text for an action chip: 'Buy 0.75' / 'ซื้อ 0.75'."""
    return label(action) + (f" {prob:.2f}" if prob is not None else "")

"""Trade plan cards for the new version's quant_5d signals (meta["plan"], see docs/signal-meta.md).

A plan says: buy or not, a reference entry (that day's close; the real fill is the next open), a target range
(P50-P75 of past favourable moves), a stop, how long to hold at most, and when to sell. Pure functions that return
HTML so tests can check them without Streamlit.
"""

from __future__ import annotations

import math

import pandas as pd

from app import theme
from app.i18n import lang

PLAN_SOURCE = "quant_5d"

EXIT_LABELS = {
    "target": ("hits the target", "แตะเป้า"),
    "stop": ("falls to the stop", "หลุด stop"),
    "trailing_stop": ("falls through the trailing stop", "หลุด trailing stop"),
    "trail": ("falls through the trailing stop", "หลุด trailing stop"),
    "time": ("holding time is up", "ครบเวลาถือ"),
    "signal_flip": ("the signal turns down", "สัญญาณกลับข้าง"),
    "flip": ("the signal turns down", "สัญญาณกลับข้าง"),
    "news_exit": ("serious bad news", "มีข่าวร้ายแรง"),
}
FLAG_LABELS = {
    "earnings_soon": ("Earnings soon", "ใกล้ประกาศงบ"),
    "earnings_in_3d": ("Earnings within 3 days", "ประกาศงบภายใน 3 วัน"),
    "high_vol": ("Volatile", "ผันผวนสูง"),
    "gap_risk": ("Gap risk", "เสี่ยง gap"),
    "news_veto": ("Bad news: entry blocked", "ข่าวลบ: งดเข้า"),
    "sector_cap": ("Sector limit reached", "เต็มเพดาน sector"),
}


def t(en: str, th: str) -> str:
    return th if lang() == "th" else en


def label(table: dict[str, tuple[str, str]], key: str) -> str:
    en_th = table.get(key)
    return t(*en_th) if en_th else key.replace("_", " ")


def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


def plan_of(meta) -> dict | None:
    """The plan dict when the signal carries a usable one (entry, targets and stop are numbers), else None."""
    p = meta.get("plan") if isinstance(meta, dict) else None
    if not isinstance(p, dict):
        return None
    if any(_num(p.get(k)) is None for k in ("entry", "target_lo", "target_hi", "stop")):
        return None
    return p


def levels(p: dict) -> dict[str, float]:
    """Percent moves from entry and the reward : risk of the low target."""
    e, lo, hi, st = (float(p[k]) for k in ("entry", "target_lo", "target_hi", "stop"))
    risk = e - st
    return {"lo_pct": lo / e - 1, "hi_pct": hi / e - 1, "stop_pct": st / e - 1,
            "rr": (lo - e) / risk if risk > 0 else float("nan")}


def plans_for_day(signals: pd.DataFrame, as_of) -> pd.DataFrame:
    """quant_5d signals on `as_of` that carry a plan, buys first, then by prob_up."""
    if signals.empty:
        return signals
    d = signals[(signals["source"] == PLAN_SOURCE) & (signals["as_of"] == as_of)]
    if d.empty:
        return d
    d = d.assign(plan=d["meta"].map(plan_of))
    d = d[d["plan"].notna()]
    d = d.assign(is_buy=d["plan"].map(lambda p: p.get("action") == "buy"),
                 in_book=d["plan"].map(lambda p: bool(p.get("selected", p.get("action") == "buy"))))
    return d.sort_values(["is_buy", "in_book", "prob_up"], ascending=[False, False, False])


def _ladder(p: dict) -> str:
    """Stop, entry, target range on one line, scaled between the stop and the high target."""
    e, lo, hi, st = (float(p[k]) for k in ("entry", "target_lo", "target_hi", "stop"))
    span = hi - st
    if span <= 0:
        return ""

    def pos(x: float) -> float:
        return max(0.0, min(100.0, (x - st) / span * 100))

    return (f'<div class="ladder"><div class="seg loss" style="left:0;width:{pos(e):.1f}%"></div>'
            f'<div class="seg gain" style="left:{pos(e):.1f}%;width:{pos(lo) - pos(e):.1f}%"></div>'
            f'<div class="seg goal" style="left:{pos(lo):.1f}%;width:{100 - pos(lo):.1f}%"></div>'
            f'<div class="tick" style="left:{pos(e):.1f}%"></div></div>')


def plan_card(ticker: str, prob: float, p: dict) -> str:
    buy = p.get("action") == "buy"
    lv = levels(p)
    hold = p.get("max_hold_days")
    act = t("BUY", "ซื้อ") if buy else t("NO BUY", "ไม่ซื้อ")
    flags = "".join(f'<span class="pill pill-warn">{theme.esc(label(FLAG_LABELS, f))}</span> '
                    for f in (p.get("risk_flags") or []))
    exits = ", ".join(label(EXIT_LABELS, x) for x in (p.get("exit_rules") or []))
    rr = "–" if math.isnan(lv["rr"]) else f"{lv['rr']:.1f} : 1"
    size = _num(p.get("size_pct"))
    rows = [
        (t("Entry", "เข้าซื้อ"), f"{float(p['entry']):,.2f}", t("next open", "ราคาเปิดวันถัดไป")),
        (t("Target", "เป้า"), f"{float(p['target_lo']):,.2f} – {float(p['target_hi']):,.2f}",
         f"{lv['lo_pct']:+.1%} … {lv['hi_pct']:+.1%}"),
        ("Stop", f"{float(p['stop']):,.2f}", f"{lv['stop_pct']:+.1%}"),
        (t("Hold up to", "ถือนานสุด"), f"{int(hold)} " + t("days", "วัน") if hold else "–",
         t("reward : risk", "กำไร : เสี่ยง") + f" {rr}"),
    ]
    grid = "".join(f'<div class="k">{theme.esc(k)}</div><div class="v">{theme.esc(v)}</div>'
                   f'<div class="n">{theme.esc(n)}</div>' for k, v, n in rows)
    foot = []
    if exits:
        foot.append(t("Sell when: ", "ขายเมื่อ: ") + exits)
    if size is not None:
        foot.append(t("Size", "ขนาดไม้") + f" {size:.0%}")
    kind = "BUY" if buy else "WAIT"
    if buy and p.get("selected") is False:  # a valid buy that did not fit the 10-position, 30%-per-sector book
        kind = "HOLD"
        foot.insert(0, t("Not in the 10-stock book (full or sector limit)", "ไม่อยู่ในพอร์ต 10 ตัว (พอร์ตเต็มหรือเกินเพดาน sector)"))
    return (f'<div class="pcard {kind}"><div class="ph"><span class="tk">{theme.esc(ticker)}</span>'
            f'<span class="chip {kind}">{theme.esc(act)} {prob:.2f}</span></div>'
            f'{_ladder(p) if buy else ""}<div class="pgrid">{grid}</div>'
            + (f'<div class="flags">{flags}</div>' if flags else "")
            + (f'<details class="pfoot"><summary>{theme.esc(" · ".join(foot))}</summary></details>' if foot else "")
            + "</div>")


def plan_cards(cards: list[str]) -> str:
    return f'<div class="pcards">{"".join(cards)}</div>'

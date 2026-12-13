"""News Event Scorer: one LLM call per ticker *extracts* events from headlines; a fixed
formula, not the LLM, turns them into a probability.

Per headline the LLM returns: event type, direction (-1/0/+1), severity 0-3 (rubric in the
prompt), whether it is new or a repeat of an earlier headline in the list, and whether it is a
surprise versus expectations. Then (all constants fixed 2026-12-13, docs/v2-design.md s.4):

    item = direction * severity * tier_weight * novelty * surprise_mult * decay(age, type)
           * post_earnings_mult * priced_in_mult
    S = sum(item);   prob_up = 0.5 + 0.25 * tanh(S / 4)

- tier_weight 1.0 / 0.7 / 0.3 (council's publisher tiers); tier 4 (clickbait) dropped.
- novelty 1.0 new, 0.3 repeat. surprise_mult 1.5 when a surprise.
- decay = 0.5 ** (age_days / half_life[type]); macro headlines are left to SPY / VIX (0).
- post-earnings focus: within POST_EARNINGS_SESSIONS after a report, earnings and guidance
  items count 1.5x, and these tickers are scored first when the call budget is tight.
- priced-in: on the item's first session, z = abnormal return vs SPY / its 60-day stdev.
  Same sign as the item and |z| >= 2 -> 0.5x (already moved). Severity >= 2 and |z| < 0.5 ->
  1.25x (big news, price has not moved yet).
- Abstain (prob 0.5, meta.abstain) when no item has severity >= 2.
- veto: >= 2 negative items with severity >= 2 from tier 1 that are not priced in.
  exit: any negative severity-3 item.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from trading_sim.signals.schema import Signal, Source

# FROZEN 2026-12-13: every constant below is a researcher choice that cannot be backtested (no
# historical news). Do not tune them on forward results; a change needs a new source name.
HORIZON_DAYS = 5
LOOKBACK_DAYS = 10            # headlines older than this are ignored
MAX_HEADLINES = 20
POST_EARNINGS_SESSIONS = 10
POST_EARNINGS_MULT = 1.5
TIER_WEIGHT = {1: 1.0, 2: 0.7, 3: 0.3}
NOVELTY_REPEAT = 0.3
SURPRISE_MULT = 1.5
SCALE = 4.0
SPAN = 0.25
HALF_LIFE_DAYS = {
    "earnings": 20.0, "guidance": 20.0,   # jump in 1-3 days, then drift for weeks
    "analyst_rating": 3.0,
    "m_and_a": 1.0,                       # priced at once
    "legal_regulatory": 10.0,
    "management": 5.0, "product": 5.0, "contract": 5.0,
    "macro": 0.0,                         # left to SPY / VIX
    "other": 3.0,
}
EVENT_TYPES = tuple(HALF_LIFE_DAYS)


class HeadlineEvent(BaseModel):
    index: int = Field(description="index of the headline in the input list")
    event_type: str = Field(description="one of: " + ", ".join(EVENT_TYPES))
    direction: int = Field(description="-1 bad for the stock, 0 neutral/unclear, 1 good")
    severity: int = Field(description="0-3, see rubric")
    is_new: bool = Field(description="false if it repeats an earlier headline in the list")
    surprise: bool = Field(description="true if clearly better or worse than expected")


class NewsExtraction(BaseModel):
    events: list[HeadlineEvent]


SYSTEM_PROMPT = """You extract facts from stock news headlines. You do NOT predict prices.
For each headline return: event_type, direction, severity, is_new, surprise.
event_type: earnings, guidance, analyst_rating, m_and_a, legal_regulatory, management,
product, contract, macro, other.
severity rubric:
3 = changes earnings or the business: guidance change, earnings beat/miss > 10%, merger or
    acquisition, major lawsuit or ban, CEO exit, fraud.
2 = important but limited: rating change by a major bank, large contract, key product launch
    or failure, industry-wide regulation.
1 = minor company news.
0 = opinion, listicle, recap, or a repeat with nothing new.
direction is for THIS company's stock. Unclear = 0. Use only the headline and summary given."""


def build_prompt(ticker: str, items: list[dict]) -> str:
    lines = [f"Ticker: {ticker}", "Headlines (index | published UTC | publisher | title | summary):"]
    for i, it in enumerate(items):
        summ = (it.get("summary") or "")[:240]
        lines.append(f"{i} | {it['published_at']} | {it['publisher']} | {it['title']} | {summ}")
    return "\n".join(lines)


@dataclass
class ScoredItem:
    index: int
    title: str
    event_type: str
    direction: int
    severity: int
    tier: int
    age_days: float
    value: float
    priced_in: str          # moved | not_moved | normal | unknown
    post_earnings: bool


def _sessions_z(close: pd.Series | None, spy: pd.Series | None, when: datetime) -> float | None:
    """Abnormal return z of the first session on/after `when` (UTC; after 20:00 UTC counts as
    the next session)."""
    if close is None or spy is None:
        return None
    c, s = close.dropna(), spy.dropna()
    rel = (c.pct_change() - s.reindex(c.index).pct_change()).dropna()
    day = pd.Timestamp(when.astimezone(timezone.utc).date())
    if when.astimezone(timezone.utc).hour >= 20:
        day += pd.Timedelta(days=1)
    pos = int(rel.index.searchsorted(day, side="left"))
    if pos >= len(rel) or pos < 30:
        return None
    sd = float(rel.iloc[max(0, pos - 60):pos].std())
    return float(rel.iloc[pos] / sd) if sd > 0 else None


def score_events(
    events: list[HeadlineEvent],
    items: list[dict],
    now: datetime,
    *,
    post_earnings: bool = False,
    close: pd.Series | None = None,
    spy: pd.Series | None = None,
) -> tuple[float, list[ScoredItem]]:
    """`items[i]` has title, publisher, tier (1-3), published (aware datetime)."""
    out: list[ScoredItem] = []
    seen = set()
    for ev in events:
        if not 0 <= ev.index < len(items) or ev.index in seen:
            continue
        seen.add(ev.index)
        it = items[ev.index]
        et = ev.event_type.strip().lower() if ev.event_type.strip().lower() in HALF_LIFE_DAYS else "other"
        d = int(np.sign(ev.direction))
        sev = int(min(3, max(0, ev.severity)))
        age = max(0.0, (now - it["published"]).total_seconds() / 86400.0)
        hl = HALF_LIFE_DAYS[et]
        decay = 0.5 ** (age / hl) if hl > 0 else 0.0
        val = d * sev * TIER_WEIGHT.get(it["tier"], 0.0) * (1.0 if ev.is_new else NOVELTY_REPEAT)
        val *= (SURPRISE_MULT if ev.surprise else 1.0) * decay
        pe = post_earnings and et in ("earnings", "guidance")
        if pe:
            val *= POST_EARNINGS_MULT
        z = _sessions_z(close, spy, it["published"])
        tag = "unknown"
        if z is not None:
            if d != 0 and np.sign(z) == d and abs(z) >= 2:
                val *= 0.5
                tag = "moved"
            elif sev >= 2 and abs(z) < 0.5:
                val *= 1.25
                tag = "not_moved"
            else:
                tag = "normal"
        out.append(ScoredItem(ev.index, it["title"], et, d, sev, it["tier"], round(age, 2), round(val, 4), tag, pe))
    return float(sum(s.value for s in out)), out


def news_event_signal(ticker: str, as_of: date, total: float, scored: list[ScoredItem], *,
                      post_earnings: bool, n_headlines: int, llm_usage: dict | None = None) -> Signal:
    material = [s for s in scored if s.severity >= 2 and s.event_type != "macro"]
    abstain = not material
    prob = 0.5 if abstain else 0.5 + SPAN * math.tanh(total / SCALE)
    neg_t1 = [s for s in material if s.direction < 0 and s.tier == 1 and s.priced_in != "moved"]
    meta = {
        "abstain": abstain,
        "score": round(total, 4),
        "post_earnings": post_earnings,
        "n_headlines": n_headlines,
        "veto": len(neg_t1) >= 2,
        "exit": any(s.direction < 0 and s.severity == 3 for s in scored),
        "items": [s.__dict__ for s in sorted(scored, key=lambda s: -abs(s.value))[:8]],
    }
    if llm_usage:
        meta["llm_usage"] = llm_usage
    return Signal(ticker=ticker, as_of=as_of, source=Source.NEWS_EVENT, prob_up=round(prob, 4),
                  confidence=0.0 if abstain else round(min(1.0, abs(total) / SCALE), 4),
                  horizon_days=HORIZON_DAYS, meta=meta)


def prepare_items(raw: list[dict], now: datetime) -> list[dict]:
    """raw items: title, publisher, published_at (ISO), summary. Adds tier and `published`;
    drops clickbait, items in the future (vs `now`) and items older than LOOKBACK_DAYS."""
    from trading_sim.council.news_ranker import classify_news_tier

    out = []
    for it in raw:
        try:
            pub = datetime.fromisoformat(str(it.get("published_at", "")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if pub.tzinfo is None:
            pub = pub.replace(tzinfo=timezone.utc)
        if pub > now or (now - pub).days > LOOKBACK_DAYS:
            continue
        tier = classify_news_tier(it.get("title", ""), it.get("publisher", ""))
        if tier == 4:
            continue
        out.append({**it, "tier": tier, "published": pub})
    out.sort(key=lambda x: x["published"], reverse=True)
    return out[:MAX_HEADLINES]


async def run_news_event(client, ticker: str, as_of: date, raw_items: list[dict], now: datetime, *,
                         post_earnings: bool = False, close: pd.Series | None = None,
                         spy: pd.Series | None = None) -> Signal:
    """One LLM call (none if there are no usable headlines)."""
    items = prepare_items(raw_items, now)
    if not items:
        return news_event_signal(ticker, as_of, 0.0, [], post_earnings=post_earnings, n_headlines=0)
    before = dict(getattr(client, "usage", {}) or {})
    ext = await client.generate_structured(system_prompt=SYSTEM_PROMPT, user_prompt=build_prompt(ticker, items),
                                           response_schema=NewsExtraction, temperature=0.0)
    after = dict(getattr(client, "usage", {}) or {})
    usage = {k: int(after.get(k, 0)) - int(before.get(k, 0)) for k in after} if after else None
    total, scored = score_events(ext.events, items, now, post_earnings=post_earnings, close=close, spy=spy)
    return news_event_signal(ticker, as_of, total, scored, post_earnings=post_earnings,
                             n_headlines=len(items), llm_usage=usage)

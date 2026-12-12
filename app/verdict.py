"""Pass / fail against the pre-registered success criteria (README). Pure functions: no Streamlit."""

from __future__ import annotations

import math

from app import data

# Pre-registered in the project plan and README; do not change after results exist.
MIN_N = 30
BRIER_MAX = 0.24
HIT_MIN = 0.55
EXCESS_MIN = 0.0


def beats_baselines(gaps: dict | None) -> bool | None:
    """True if the source's Brier is lower than every baseline's on the same tickers and dates, with the whole 95%
    interval of the gap below 0; None when there is nothing to compare yet."""
    if not gaps or any(gaps.get(b) is None for b in data.BASELINES):
        return None
    if any(math.isnan(gaps[b]["hi"]) for b in data.BASELINES):
        return None
    return all(gaps[b]["hi"] < 0 for b in data.BASELINES)


def _nan(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def checks(row, beats: bool | None = None) -> dict[str, bool | None]:
    """Per-criterion result, judged on the whole 95% interval (README, Success Criteria): a criterion is met only
    when the interval clears the bar. None when the interval is undefined (too few dates / no non-flat signals)."""
    b_hi, h_lo, e_lo = row.get("brier_hi"), row.get("hit_rate_lo"), row.get("mean_excess_lo")
    return {
        "n": row["n"] >= MIN_N,
        "brier": None if _nan(b_hi) else b_hi <= BRIER_MAX,
        "hit": None if _nan(h_lo) else h_lo > HIT_MIN,
        "excess": None if _nan(e_lo) else e_lo > EXCESS_MIN,
        "baselines": beats,
    }


def verdict(row, beats: bool | None = None) -> str:
    """'early' | 'pass' | 'fail'. Passing needs every criterion, including beating both baselines."""
    c = checks(row, beats)
    if not c["n"]:
        return "early"
    return "pass" if all(c[k] is True for k in ("brier", "hit", "excess", "baselines")) else "fail"


def overall(sb, beats: dict[str, bool | None]) -> tuple[str, list[str]]:
    """'edge' (with passing sources) | 'none' | 'early'."""
    v = {r["source"]: verdict(r, beats.get(r["source"])) for _, r in sb.iterrows()}
    winners = [s for s, x in v.items() if x == "pass"]
    if winners:
        return "edge", winners
    if v and all(x == "fail" for x in v.values()):
        return "none", []
    return "early", []


def fmt_ci(row, name: str, kind: str) -> str:
    """'0.231 [0.210–0.252]' for brier, '58% [51–64%]' for rates, '+0.40% [−0.20…+1.00%]' for returns."""
    v, lo, hi = row.get(name), row.get(f"{name}_lo"), row.get(f"{name}_hi")
    if _nan(v):
        return "–"
    if kind == "brier":
        main, rng = f"{v:.3f}", (None if _nan(lo) else f"{lo:.3f}–{hi:.3f}")
    elif kind == "rate":
        main, rng = f"{v:.0%}", (None if _nan(lo) else f"{lo * 100:.0f}–{hi:.0%}")
    else:
        main, rng = f"{v:+.2%}", (None if _nan(lo) else f"{lo:+.2%} … {hi:+.2%}")
    return main + (f" [{rng}]" if rng else "")

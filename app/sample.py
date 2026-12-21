"""Deterministic sample ledger so the dashboard runs before the daily runner has data.

Signals are random (no edge by construction) and are scored with the real
`trading_sim.evaluation.score` against synthetic prices, so every number on the
dashboard is computed the same way it will be for real data.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from trading_sim.evaluation import score
from trading_sim.ledger import Ledger
from trading_sim.signals.combine import combine
from trading_sim.signals.schema import Signal, Source, direction_from_prob

TICKERS = ["AAPL", "MSFT", "NVDA", "TSLA", "AMZN"]
PERSONAS = ["Value Investor", "Growth Hunter", "Macro Strategist", "Risk Manager", "Contrarian"]
STRATEGIES = ["trend_atr_vol", "regime_adaptive_v5", "cross_sectional_mom", "buy_hold"]
REGIMES = ["bull_quiet", "bull_volatile", "bear_quiet", "bear_volatile", "sideways"]
HORIZON = 5


def synthetic_prices(tickers: list[str], days: int, seed: int) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=pd.Timestamp("2026-11-27"), periods=days)
    out = {}
    for i, t in enumerate(tickers + ["SPY"]):
        rets = rng.normal(0.0004, 0.018 if t != "SPY" else 0.009, days)
        close = 100 * (1 + i * 0.35) * np.cumprod(1 + rets)
        open_ = close / (1 + rng.normal(0, 0.006, days))
        spread = np.abs(rng.normal(0, 0.01, days)) * close
        out[t] = pd.DataFrame({
            "Open": open_, "Close": close,
            "High": np.maximum(open_, close) + spread, "Low": np.minimum(open_, close) - spread,
            "Volume": rng.integers(2_000_000, 9_000_000, days).astype(float),
        }, index=idx)
    return out


def _council_meta(rng: np.random.Generator, ticker: str, prob: float) -> dict:
    votes = []
    for p in PERSONAS:
        vp = float(np.clip(prob + rng.normal(0, 0.12), 0.02, 0.98))
        votes.append({"persona": p, "vote": direction_from_prob(vp).value, "prob_up": round(vp, 2),
                      "reason": f"Sample reasoning from {p} about {ticker}."})
    return {
        "votes": votes,
        "headlines": [f"{ticker}: sample headline {k + 1} (synthetic)" for k in range(3)],
        "summary": f"Sample debate summary for {ticker}. Real summaries come from the council run.",
        "llm_usage": {"calls": 8, "prompt_tokens": int(rng.integers(9000, 14000)),
                      "output_tokens": int(rng.integers(1500, 3000))},
    }


def _quant_meta(rng: np.random.Generator, prob: float) -> dict:
    probs = {s: round(float(np.clip(prob + rng.normal(0, 0.08), 0.02, 0.98)), 2) for s in STRATEGIES}
    return {"strategy": max(probs, key=lambda s: abs(probs[s] - 0.5)),
            "regime": str(rng.choice(REGIMES)), "strategy_probs": probs}


def _candidates(ticker, as_of, close, spy, rng) -> list[Signal]:
    """reversal and news_split from the real rules; fake headline times (0-2 inside the window)."""
    from datetime import UTC, datetime, time, timedelta

    from trading_sim.strategies.reversal import news_split_signal, reversal_signal
    hi = datetime.combine(as_of, time(21, 0), tzinfo=UTC)
    window = (hi - timedelta(days=1), hi)
    news = [hi - timedelta(hours=float(h)) for h in rng.uniform(1, 23, int(rng.choice([0, 0, 1, 2])))]
    try:
        return [reversal_signal(ticker, as_of, close, spy),
                news_split_signal(ticker, as_of, close, spy, news, window)]
    except ValueError:  # not enough history yet
        return []


def build_sample(seed: int = 7, days: int = 60, signal_days: int = 30) -> tuple[Ledger, dict[str, pd.DataFrame]]:
    rng = np.random.default_rng(seed)
    prices = synthetic_prices(TICKERS, days, seed)
    dates = prices["SPY"].index
    ledger = Ledger(":memory:")
    spy = prices["SPY"]["Close"]
    news_rng = np.random.default_rng(seed + 1)  # separate stream: the other sample numbers stay as they were
    for d_i in range(len(dates) - signal_days, len(dates)):
        as_of = dates[d_i].date()
        for t in TICKERS:
            pc = float(np.clip(rng.beta(5, 5), 0.05, 0.95))
            pq = float(np.clip(rng.beta(4, 4), 0.05, 0.95))
            council = Signal(ticker=t, as_of=as_of, source=Source.COUNCIL, prob_up=pc,
                             confidence=float(rng.uniform(0.3, 0.9)), meta=_council_meta(rng, t, pc))
            quant = Signal(ticker=t, as_of=as_of, source=Source.QUANT, prob_up=pq,
                           confidence=float(rng.uniform(0.3, 0.9)), meta=_quant_meta(rng, pq))
            rnd = Signal(ticker=t, as_of=as_of, source=Source.RANDOM, prob_up=float(rng.uniform(0.25, 0.75)))
            up = Signal(ticker=t, as_of=as_of, source=Source.ALWAYS_UP, prob_up=0.55)
            sigs = [council, quant, combine(council, quant), rnd, up]
            sigs += _candidates(t, as_of, prices[t]["Close"], spy, news_rng)
            for sig in sigs:
                sid = ledger.record(sig)
                if d_i + HORIZON < len(dates):
                    close = prices[t]["Close"]
                    r = float(close.iloc[d_i + HORIZON] / close.iloc[d_i] - 1)
                    s = float(spy.iloc[d_i + HORIZON] / spy.iloc[d_i] - 1)
                    ledger.record_outcome(sid, score(sig, r, s))
    return ledger, prices


# ---- new version (roadmap 2026-12): a labelled sample of quant_5d trade plans and closed trades ------------------
# The real quant_5d source lives in src/trading_sim/v2 (Core). Until its data exists this lets the dashboard show
# what the plan cards and the trade journal look like. Same synthetic prices, no edge by construction.

PLAN_HOLD = 10


def _plan(o: pd.DataFrame, i: int, prob: float) -> dict:
    hi, lo, cl = o["High"], o["Low"], o["Close"]
    atr = float((hi - lo).iloc[max(0, i - 13): i + 1].mean())
    entry = float(cl.iloc[i])
    buy = prob >= 0.58
    return {
        "action": "buy" if buy else "no_buy",
        "entry": round(entry, 2),
        "target_lo": round(entry + 1.5 * atr, 2),
        "target_hi": round(entry + 2.5 * atr, 2),
        "stop": round(entry - 1.2 * atr, 2),
        "trail_atr": 2.0,
        "max_hold_days": PLAN_HOLD,
        "exit_rules": ["target", "trailing_stop", "time", "signal_flip"],
        "risk_flags": ["earnings_soon"] if i % 9 == 0 else [],
        "size_pct": 0.1 if buy else None,
        "atr": round(atr, 2),
        "reasons": ["RSI2 oversold", "above SMA50"] if buy else ["trend down"],
        "selected": buy and i % 4 != 0,  # some buys do not fit the 10-position book
    }


def _simulate(o: pd.DataFrame, i: int, plan: dict) -> dict | None:
    """Enter at the next open; exit at the stop, the low target, or the close after max_hold_days."""
    if i + 1 >= len(o):
        return None
    entry_px = float(o["Open"].iloc[i + 1])
    risk = entry_px - plan["stop"]
    if risk <= 0:
        return None  # opened below the stop: no trade
    mfe = mae = 0.0
    for k in range(i + 1, min(len(o), i + 1 + plan["max_hold_days"])):
        h, low = float(o["High"].iloc[k]), float(o["Low"].iloc[k])
        mfe, mae = max(mfe, h / entry_px - 1), min(mae, low / entry_px - 1)
        if low <= plan["stop"]:
            px = min(plan["stop"], float(o["Open"].iloc[k]))  # a gap fills worse
            return {"exit_i": k, "exit_px": px, "reason": "stop", "mfe": mfe, "mae": mae, "risk": risk,
                    "entry_px": entry_px}
        if h >= plan["target_lo"]:
            px = max(plan["target_lo"], float(o["Open"].iloc[k]))
            return {"exit_i": k, "exit_px": px, "reason": "target", "mfe": mfe, "mae": mae,
                    "risk": risk, "entry_px": entry_px}
    if i + plan["max_hold_days"] >= len(o):
        return None  # still open
    k = i + plan["max_hold_days"]
    return {"exit_i": k, "exit_px": float(o["Close"].iloc[k]), "reason": "time", "mfe": mfe, "mae": mae, "risk": risk,
            "entry_px": entry_px}


def build_sample_v2(prices: dict[str, pd.DataFrame], signal_days: int = 30, seed: int = 11,
                    first_id: int = 1_000_000) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(signals, outcomes, trades) for source quant_5d, shaped like Ledger.list_signals / list_outcomes /
    list_trade_results."""
    from trading_sim.signals.schema import Source as _S
    rng = np.random.default_rng(seed)
    spy = prices["SPY"]
    dates = spy.index
    sigs, outs, trades = [], [], []
    sid = first_id
    for d_i in range(len(dates) - signal_days, len(dates)):
        as_of = dates[d_i].date()
        for t in TICKERS:
            o = prices[t]
            p = float(np.clip(rng.beta(4, 4), 0.05, 0.95))
            plan = _plan(o, d_i, p)
            sig = Signal(ticker=t, as_of=as_of, source=_S.QUANT, prob_up=p, confidence=float(rng.uniform(0.4, 0.8)))
            sid += 1
            sigs.append({"id": sid, "ticker": t, "as_of": as_of, "source": "quant_5d", "horizon_days": HORIZON,
                         "prob_up": p, "confidence": sig.confidence, "direction": sig.direction.value,
                         "meta": {"plan": plan, "sample": True}})
            if d_i + HORIZON < len(dates):
                r = float(o["Close"].iloc[d_i + HORIZON] / o["Open"].iloc[d_i + 1] - 1)
                s = float(spy["Close"].iloc[d_i + HORIZON] / spy["Open"].iloc[d_i + 1] - 1)
                oc = score(sig, r, s)
                outs.append({"signal_id": sid, "ticker": t, "as_of": as_of, "source": "quant_5d",
                             "horizon_days": HORIZON, "direction": sig.direction.value, "prob_up": p,
                             "realized_return": r, "spy_return": s, "excess_return": oc.excess_return, "up": oc.up,
                             "hit": oc.hit, "brier": oc.brier, "beat_spy": oc.beat_spy,
                             "brier_vs_spy": oc.brier_vs_spy, "hit_vs_spy": oc.hit_vs_spy, "cc_return": None,
                             "spy_cc_return": None, "scored_at": None, "excess_return_v1": oc.excess_return_v1})
            if plan["action"] == "buy" and (x := _simulate(o, d_i, plan)) is not None:
                k = x["exit_i"]
                spy_ret = float(spy["Close"].iloc[k] / spy["Open"].iloc[d_i + 1] - 1)
                trades.append({"signal_id": sid, "ticker": t, "as_of": as_of, "source": "quant_5d",
                               "entry_date": dates[d_i + 1].date(), "entry_px": x["entry_px"],
                               "exit_date": dates[k].date(), "exit_px": x["exit_px"], "exit_reason": x["reason"],
                               "r_multiple": (x["exit_px"] - x["entry_px"]) / x["risk"] if x["risk"] > 0 else 0.0,
                               "ret": x["exit_px"] / x["entry_px"] - 1, "spy_ret": spy_ret,
                               "hold_days": k - d_i, "mfe": x["mfe"], "mae": x["mae"],
                               "selected": bool(plan.get("selected", True)), "size_pct": plan.get("size_pct")})
    out = pd.DataFrame(outs)
    if not out.empty:  # same dtypes as Ledger.list_outcomes
        out = out.astype({"up": int, "beat_spy": int, "hit": float, "hit_vs_spy": float})
    return pd.DataFrame(sigs), out, pd.DataFrame(trades)

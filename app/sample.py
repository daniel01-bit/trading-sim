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

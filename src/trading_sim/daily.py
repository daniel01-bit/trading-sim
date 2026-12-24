"""One daily run: council, quant and combined signals into the ledger, then score what is due.

Every function that touches the network takes its data source as an argument, so the
logic is testable offline. `scripts/daily_run.py` wires in the real sources.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from trading_sim.evaluation.scoring import score
from trading_sim.ledger.store import Ledger
from trading_sim.signals.combine import combine
from trading_sim.sessions import (FINAL_DELAY, final_bars, is_final, missing_sessions, session_close,
                                  sessions_after)
from trading_sim.signals.schema import Signal, Source

log = logging.getLogger(__name__)

HORIZON_DAYS = 5
ACTIVE_STRATEGIES = ("trend_atr_vol", "regime_adaptive_v5", "cross_sectional_mom")
VOTE_TO_DIRECTION = {"BUY": "up", "SELL": "down", "HOLD": "flat"}

# Pre-registered 2026-12-01: a strategy's position weight w in [0, 1] maps to
# prob_up = 0.5 + QUANT_PROB_SPAN * (2w - 1), i.e. [0.25, 0.75]. Do not tune on forward results.
QUANT_PROB_SPAN = 0.25

# Pre-registered 2026-12-01 baselines (do not tune on forward results):
# - random: a prob drawn uniformly from the quant range [0.25, 0.75], seeded by (ticker, date)
# - always_up: a fixed 0.55, close to the share of 5-day windows in which large US stocks rise
ALWAYS_UP_PROB = 0.55

# ticker -> daily prices indexed by date, with columns "open" and "close" (any case)
PriceFetcher = Callable[[str], pd.DataFrame]


def weight_to_prob(weight: float) -> float:
    w = min(1.0, max(0.0, float(weight)))
    return 0.5 + QUANT_PROB_SPAN * (2.0 * w - 1.0)


# ---- quant (price) -------------------------------------------------------------------------


def _until(series: pd.Series, as_of: date) -> pd.Series:
    idx = pd.to_datetime(series.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    return series[idx.normalize() <= pd.Timestamp(as_of)]


def quant_signal(ticker: str, as_of: date, ohlcv: dict[str, pd.Series], spy_close: pd.Series) -> Signal:
    """Signal from the strategy chosen on the first 70% of history (in-sample only)."""
    from trading_sim.quant.indicators import compute_indicators
    from trading_sim.quant.market_context import compute_quant_score_and_regime
    from trading_sim.quant.performance import evaluate_strategy, pick_best_active_strategy
    from trading_sim.quant.signals import generate_signals

    # never let a bar after as_of (e.g. today's intraday bar) into the forecast
    ohlcv = {k: _until(v, as_of) for k, v in ohlcv.items()}
    spy_close = _until(spy_close, as_of)
    close = ohlcv["close"]
    if close.empty or close.index[-1].date() != as_of:
        raise ValueError(f"no {ticker} close for {as_of}")
    ind = compute_indicators(ohlcv)
    strategies, _, _ = generate_signals(close, ind, benchmark_close=spy_close)
    results = {
        k: evaluate_strategy(close, s, fee=0.001, shift_signal=True, ind=ind, benchmark_close=spy_close)
        for k, s in strategies.items()
    }
    best = pick_best_active_strategy(results, close=close, signals=strategies, ind=ind)
    regime = compute_quant_score_and_regime(close, ind, results[best])
    probs = {k: round(weight_to_prob(strategies[k].iloc[-1]), 4) for k in ACTIVE_STRATEGIES if k in strategies}
    return Signal(
        ticker=ticker,
        as_of=as_of,
        source=Source.QUANT,
        prob_up=probs[best],
        confidence=min(1.0, max(0.0, float(regime.get("quant_score", 50)) / 100.0)),
        horizon_days=HORIZON_DAYS,
        meta={
            "strategy": best,
            "regime": str(regime.get("regime", "")),
            "strategy_probs": probs,
            "quant_score": regime.get("quant_score"),
        },
    )


# ---- baselines -----------------------------------------------------------------------------


def baseline_signals(ticker: str, as_of: date) -> list[Signal]:
    """What a source has to beat besides a coin flip: a random guess and a permanent bull."""
    digest = hashlib.sha256(f"{ticker.upper()}|{as_of.isoformat()}".encode()).digest()
    u = int.from_bytes(digest[:8], "big") / 2**64
    return [
        Signal(ticker=ticker, as_of=as_of, source=Source.RANDOM, prob_up=round(0.25 + 0.5 * u, 4),
               horizon_days=HORIZON_DAYS, meta={"seed": f"{ticker.upper()}|{as_of.isoformat()}"}),
        Signal(ticker=ticker, as_of=as_of, source=Source.ALWAYS_UP, prob_up=ALWAYS_UP_PROB,
               direction="up", horizon_days=HORIZON_DAYS),
    ]


# ---- council (news) ------------------------------------------------------------------------


def council_signal(record, as_of: date) -> Signal:
    """Signal from a finished council session: the mean of the five final-vote probabilities."""
    votes = record.stage3_votes
    if not votes:
        raise ValueError("council session has no final votes")
    prob = sum(v.prob_up_5d for v in votes) / (100.0 * len(votes))
    conf = sum(v.confidence for v in votes) / (10.0 * len(votes))
    return Signal(
        ticker=record.ticker,
        as_of=as_of,
        source=Source.COUNCIL,
        prob_up=prob,
        confidence=conf,
        horizon_days=HORIZON_DAYS,
        meta={
            "votes": [
                {
                    "persona": v.agent_name,
                    "vote": VOTE_TO_DIRECTION.get(v.vote, "flat"),
                    "prob_up": v.prob_up_5d / 100.0,
                    "reason": v.reasoning,
                }
                for v in votes
            ],
            "headlines": [n.title for n in record.raw_news][:10],
            "summary": record.fact_briefing.executive_summary,
            "verdict": record.final_verdict,
            "session_id": record.session_id,
        },
    )


# ---- scoring -------------------------------------------------------------------------------


def _norm_prices(prices: pd.DataFrame | pd.Series) -> pd.DataFrame:
    df = prices.to_frame("close") if isinstance(prices, pd.Series) else prices.rename(columns=str.lower)
    df = df.dropna(subset=["close"]).copy()
    idx = pd.to_datetime(df.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


def horizon_return(closes: pd.Series, as_of: date, horizon: int) -> float | None:
    """Close-to-close return from as_of to `horizon` trading days later; None if not yet known.
    Secondary measure only: it includes the after-hours move nobody could trade."""
    s = _norm_prices(closes)["close"]
    ts = pd.Timestamp(as_of)
    if ts not in s.index:
        return None
    i = int(s.index.get_loc(ts))
    if i + horizon >= len(s):
        return None
    entry, exit_px = float(s.iloc[i]), float(s.iloc[i + horizon])
    if pd.isna(entry) or entry <= 0 or pd.isna(exit_px) or exit_px <= 0:
        return None
    return float(exit_px / entry - 1.0)


def tradable_return(prices: pd.DataFrame, as_of: date, horizon: int) -> float | None:
    """Primary measure: buy at the open of the session after as_of, sell at the close
    `horizon` sessions after as_of. None if not yet known or no open price."""
    df = _norm_prices(prices)
    if "open" not in df.columns:
        return None
    ts = pd.Timestamp(as_of)
    if ts not in df.index:
        return None
    i = int(df.index.get_loc(ts))
    if i + horizon >= len(df):
        return None
    entry = df["open"].iloc[i + 1]
    exit_px = df["close"].iloc[i + horizon]
    if pd.isna(entry) or entry <= 0 or pd.isna(exit_px) or exit_px <= 0:
        return None
    return float(exit_px / entry - 1.0)


def scoring_window(prices: pd.DataFrame | pd.Series, as_of: date, horizon: int,
                   now: datetime | None = None) -> pd.DataFrame | None:
    """The bars of as_of and the next `horizon` exchange sessions, or None while any of them is
    missing or not final yet. Bug fix 2026-12-23: scoring used to count rows, so a bar missing
    from Yahoo stretched the window by a session, and a run during market hours scored on an
    unfinished bar (docs/strategies-tried.md "Bug fixes")."""
    df = _norm_prices(final_bars(prices, now or datetime.now(timezone.utc)))
    want = sessions_after(as_of, horizon)
    if len(want) < horizon + 1 or any(d not in df.index for d in want):
        return None
    return df.loc[want]


UNFINISHED_REASON = "scored before the exit session's bar was final (intraday); re-scored on the final bar"


def rescore_unfinished(ledger: Ledger) -> int:
    """Bug fix 2026-12-24 (owner approved): an outcome scored before its exit session's close
    (+ FINAL_DELAY) used an unfinished bar. Move it to outcomes_superseded so score_due scores it
    again on the final bar. Only those rows change; the old values stay for audit. In the
    collected ledger this is the 160 outcomes for as_of 2026-12-08 scored at 15:42 UTC on 15 Dec."""
    oc = ledger.list_outcomes()
    n = 0
    for r in oc.itertuples():
        exit_day = sessions_after(r.as_of, int(r.horizon_days))[-1]
        scored = datetime.fromisoformat(str(r.scored_at)).replace(tzinfo=timezone.utc)
        if scored < session_close(exit_day) + FINAL_DELAY:
            n += ledger.supersede_outcome(int(r.signal_id), UNFINISHED_REASON)
    if n:
        log.warning("moved %d outcome(s) scored on an unfinished bar to outcomes_superseded", n)
    return n


def score_due(ledger: Ledger, get_prices: PriceFetcher, benchmark: str = "SPY",
              now: datetime | None = None) -> int:
    """Score every unscored signal whose horizon has passed. Returns how many were scored.
    A signal waits (stays unscored) while any session of its window is missing or unfinished."""
    pending = ledger.unscored()
    if not pending:
        return 0
    now = now or datetime.now(timezone.utc)
    cache: dict[str, pd.DataFrame] = {}
    gaps: dict[str, set[date]] = {}

    def prices(t: str) -> pd.DataFrame:
        if t not in cache:
            cache[t] = get_prices(t)
        return cache[t]

    def window(t: str, sig) -> pd.DataFrame | None:
        w = scoring_window(prices(t), sig.as_of, sig.horizon_days, now)
        if w is None:
            idx = _norm_prices(final_bars(prices(t), now)).index
            for d in missing_sessions(idx, sig.as_of, sig.horizon_days):
                if is_final(d, now):  # a finished session with no bar: a data gap, not just "not yet"
                    gaps.setdefault(t, set()).add(d)
        return w

    n = 0
    for sid, sig in pending:
        try:
            wt, wb = window(sig.ticker, sig), window(benchmark, sig)
            if wt is None or wb is None:
                continue
            r = tradable_return(wt, sig.as_of, sig.horizon_days)
            b = tradable_return(wb, sig.as_of, sig.horizon_days)
            rc = horizon_return(wt, sig.as_of, sig.horizon_days)
            bc = horizon_return(wb, sig.as_of, sig.horizon_days)
        except Exception as exc:  # one bad ticker must not stop the run
            log.warning("could not score %s %s: %s", sig.ticker, sig.as_of, exc)
            continue
        if r is None or b is None:
            continue
        ledger.record_outcome(sid, score(sig, r, b, cc_return=rc, spy_cc_return=bc))
        n += 1
    for t, ds in sorted(gaps.items()):
        msg = f"price data for {t} has no bar for finished session(s) {', '.join(map(str, sorted(ds)))}; " \
              "signals needing them stay unscored until the bar comes back"
        log.warning(msg)
        print(f"::warning::{msg}")
    return n


# ---- the whole run -------------------------------------------------------------------------


NEW_YORK = ZoneInfo("America/New_York")
MARKET_OPEN = time(9, 30)


def next_open_after(as_of: date) -> datetime:
    """09:30 New York time on the first weekday after `as_of`, as an aware datetime (zoneinfo
    handles DST). Exchange holidays are not modelled: on a holiday this is earlier than the real
    open, which only makes the cutoff stricter."""
    d = as_of + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return datetime.combine(d, MARKET_OPEN, NEW_YORK)


def news_is_current(as_of: date, now: datetime) -> bool:
    """Whether news fetched at `now` is fair to use for signals dated `as_of` (the council and
    news_split). Returns are scored from the next open, so headlines up to that open could be
    traded on; anything later is look-ahead. `now` must be timezone-aware."""
    return now < next_open_after(as_of)


@dataclass
class RunReport:
    as_of: date
    recorded: dict[str, list[str]] = field(default_factory=lambda: {s.value: [] for s in Source})
    failed: dict[str, list[str]] = field(default_factory=lambda: {s.value: [] for s in Source})
    scored: int = 0
    rescored: int = 0
    llm_usage: dict[str, int] = field(default_factory=dict)

    def lines(self) -> list[str]:
        out = [f"as_of {self.as_of}"]
        for s in Source:
            ok, bad = self.recorded[s.value], self.failed[s.value]
            out.append(f"{s.value:9s} recorded {len(ok)} {ok}" + (f" | failed {bad}" if bad else ""))
        if self.rescored:
            out.append(f"re-scoring {self.rescored} outcome(s) that had been scored on an unfinished bar"
                       " (old values in outcomes_superseded)")
        out.append(f"scored {self.scored} signal(s) whose horizon has passed")
        if self.llm_usage:
            out.append("llm usage " + ", ".join(f"{k}={v}" for k, v in self.llm_usage.items()))
        return out


def _record_candidates(ledger, report, ticker, as_of, get_ohlcv, spy, get_news, news_window, already=()) -> None:
    """reversal and news_split; a failure here never blocks quant or the council."""
    from trading_sim.strategies.reversal import news_split_signal, reversal_signal

    need_rev = (ticker, "reversal") not in already
    need_ns = get_news is not None and news_window is not None and (ticker, "news_split") not in already
    if not (need_rev or need_ns):
        return
    try:
        close = get_ohlcv(ticker)["close"]
    except Exception as exc:
        log.warning("candidates price fetch failed for %s: %s", ticker, exc)
        if need_rev:
            report.failed["reversal"].append(ticker)
        if need_ns:
            report.failed["news_split"].append(ticker)
        return
    if need_rev:
        try:
            ledger.record(reversal_signal(ticker, as_of, close, spy))
            report.recorded["reversal"].append(ticker)
        except Exception as exc:
            log.warning("reversal failed for %s: %s", ticker, exc)
            report.failed["reversal"].append(ticker)
            return
    if need_ns:
        try:
            ledger.record(news_split_signal(ticker, as_of, close, spy, get_news(ticker), news_window))
            report.recorded["news_split"].append(ticker)
        except Exception as exc:
            log.warning("news_split failed for %s: %s", ticker, exc)
            report.failed["news_split"].append(ticker)


def _usage_delta(before: dict[str, int], after: dict[str, int]) -> dict[str, int]:
    return {k: int(after.get(k, 0)) - int(before.get(k, 0)) for k in after}


def _existing_signal(done: pd.DataFrame, ticker: str, source: Source, as_of: date) -> Signal:
    row = done[(done["ticker"] == ticker) & (done["source"] == source.value)].iloc[0]
    return Signal(
        ticker=ticker,
        as_of=as_of,
        source=source,
        prob_up=row["prob_up"],
        confidence=row["confidence"],
        horizon_days=int(row["horizon_days"]),
        meta=row["meta"],
    )


async def run_daily(
    *,
    ledger: Ledger,
    tickers: Iterable[str],
    as_of: date,
    get_ohlcv: Callable[[str], dict[str, pd.Series]],
    get_prices: PriceFetcher,
    run_council: Callable[[str], Awaitable[object]] | None,
    council_tickers: Iterable[str] | None = None,
    llm_usage: Callable[[], dict[str, int]] | None = None,
    get_news: Callable[[str], list[datetime]] | None = None,
    news_window: tuple[datetime, datetime] | None = None,
    council_timeout_s: float = 600.0,
    council_budget_s: float = 2400.0,
) -> RunReport:
    """Record today's signals for each ticker, then score everything that is due.

    Quant and the two baselines run on every ticker in `tickers`. The council (and so the
    combined signal) runs only on `council_tickers` (default: all of `tickers`), because each
    council session costs LLM calls. `run_council` is None when no LLM key is configured.
    `llm_usage` returns the LLM client's running token totals; each council signal stores the
    difference for its session in meta["llm_usage"].

    `reversal` is recorded with quant. `news_split` also needs `get_news` (ticker -> headline
    publish times, UTC) and `news_window`; leave them None when the news is not current.

    All price-based sources are recorded first; the council runs after, each session capped
    at `council_timeout_s` and all of them at `council_budget_s`, so a rate-limited LLM can
    cost council signals but never the rest of the day's data.
    """
    report = RunReport(as_of=as_of)
    norm = lambda ts: [t.strip().upper() for t in ts if t.strip()]  # noqa: E731
    quant_list = norm(tickers)
    council_list = norm(council_tickers) if council_tickers is not None else list(quant_list)
    quant_list += [t for t in council_list if t not in quant_list]
    spy = get_ohlcv("SPY")["close"]
    done = ledger.list_signals(start=as_of, end=as_of)
    already = {(r.ticker, r.source) for r in done.itertuples()}
    usage_start = dict(llm_usage()) if llm_usage else {}

    # Phase 1: every price-based source for every ticker. Cheap and fast, so it never waits
    # behind a slow or rate-limited LLM.
    quants: dict[str, Signal] = {}
    for ticker in quant_list:
        if (ticker, "quant") in already:
            # first write wins: reuse the quant signal already in the ledger, not a fresh one
            quants[ticker] = _existing_signal(done, ticker, Source.QUANT, as_of)
        else:
            try:
                quants[ticker] = quant_signal(ticker, as_of, get_ohlcv(ticker), spy)
                ledger.record(quants[ticker])
                report.recorded["quant"].append(ticker)
            except Exception as exc:
                log.warning("quant failed for %s: %s", ticker, exc)
                report.failed["quant"].append(ticker)
        if ticker in quants:
            for b in baseline_signals(ticker, as_of):
                if (ticker, b.source.value) not in already:
                    ledger.record(b)
                    report.recorded[b.source.value].append(ticker)
        _record_candidates(ledger, report, ticker, as_of, get_ohlcv, spy, get_news, news_window, already)

    # Phase 2: the council, one session per ticker, each capped in time. A council already in the
    # ledger is reused, so a later run (even one with the council off) still records combined.
    loop = asyncio.get_running_loop()
    deadline = loop.time() + council_budget_s
    for ticker in council_list:
        c = None
        if (ticker, "council") in already:
            c = _existing_signal(done, ticker, Source.COUNCIL, as_of)
        elif run_council is None:
            continue
        else:
            left = deadline - loop.time()
            if left <= 0:
                log.warning("council time budget used up; skipping %s", ticker)
                report.failed["council"].append(ticker)
                continue
            try:
                before = dict(llm_usage()) if llm_usage else {}
                rec = await asyncio.wait_for(run_council(ticker), timeout=min(council_timeout_s, left))
                c = council_signal(rec, as_of)
                if llm_usage:
                    c = c.model_copy(update={"meta": {**c.meta, "llm_usage": _usage_delta(before, llm_usage())}})
                ledger.record(c)
                report.recorded["council"].append(ticker)
            except Exception as exc:
                log.warning("council failed for %s: %s", ticker, exc or type(exc).__name__)
                report.failed["council"].append(ticker)
                continue
        if c is not None and ticker in quants and (ticker, "combined") not in already:
            ledger.record(combine(c, quants[ticker]))
            report.recorded["combined"].append(ticker)
    if llm_usage:
        report.llm_usage = _usage_delta(usage_start, llm_usage())
    report.rescored = rescore_unfinished(ledger)
    report.scored = score_due(ledger, get_prices)
    return report

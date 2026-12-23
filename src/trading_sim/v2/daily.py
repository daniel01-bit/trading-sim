"""The v2 daily run. Runs as its own workflow step after the original daily run, so a failure
here can never cost the original sources a day of data.

Order: extra data -> news_event -> quant_5d (+ trade plan, which reads the news veto) ->
follow_spy -> earnings_drift -> combined_v2 -> score due signals and trade plans.
Every network call is injected (see `Fetchers`), so the logic is testable offline.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

from trading_sim.ledger.store import Ledger
from trading_sim.sessions import final_bars, sessions_between
from trading_sim.signals.schema import Signal, Source
from trading_sim.v2 import universe as U
from trading_sim.v2.aux_store import AuxStore
from trading_sim.v2.baselines import follow_spy_prob, follow_spy_signal
from trading_sim.v2.combine import combine_v2, fit_state
from trading_sim.v2.earnings import signal_for
from trading_sim.v2.features import compute_features, norm_ohlcv, tradable_forward_return
from trading_sim.v2.news_event import POST_EARNINGS_SESSIONS
from trading_sim.v2.planner import EXIT_PROB, MAX_HOLD, make_plan, pick_portfolio
from trading_sim.v2.quant5d import build_panel, fit_as_of, quant5d_signal
from trading_sim.v2.trades import simulate_trade

log = logging.getLogger(__name__)
V2_SOURCES = ("quant_5d", "follow_spy", "earnings_drift", "news_event", "combined_v2")


@dataclass
class Fetchers:
    history: Callable[[str], pd.DataFrame]                      # ticker -> OHLCV (lower-case)
    earnings: Callable[[str], list[dict]] | None = None         # ticker -> collect.fetch_earnings rows
    iv: Callable[[str, date], dict] | None = None
    news: Callable[[str], list[dict]] | None = None             # ticker -> collect.fetch_news items
    news_event: Callable[..., Awaitable[Signal]] | None = None  # (ticker, as_of, items, post_earnings, close, spy)


@dataclass
class V2Report:
    as_of: date
    recorded: dict[str, list[str]] = field(default_factory=lambda: {s: [] for s in V2_SOURCES})
    failed: dict[str, list[str]] = field(default_factory=lambda: {s: [] for s in V2_SOURCES})
    aux: dict[str, int] = field(default_factory=dict)
    plans_buy: list[str] = field(default_factory=list)
    trades_scored: int = 0
    scored: int = 0

    def lines(self) -> list[str]:
        out = [f"v2 as_of {self.as_of}"]
        for s in V2_SOURCES:
            ok, bad = self.recorded[s], self.failed[s]
            out.append(f"{s:14s} recorded {len(ok)}" + (f" | failed {bad}" if bad else ""))
        out.append(f"buy plans (* = picked for the 10-position book) {self.plans_buy}")
        out.append("aux " + ", ".join(f"{k}={v}" for k, v in self.aux.items()))
        out.append(f"scored {self.scored} signal(s), {self.trades_scored} trade plan(s)")
        return out


def _next_earnings(aux: AuxStore, ticker: str, as_of: date) -> date | None:
    e = aux.earnings(ticker)
    if e.empty:
        return None
    days = sorted(date.fromisoformat(str(a)[:10]) for a in e["announced"])
    fut = [d for d in days if d > as_of]
    return fut[0] if fut else None


def _post_earnings(aux: AuxStore, ticker: str, as_of: date, calendar: pd.DatetimeIndex) -> bool:
    e = aux.earnings(ticker)
    if e.empty:
        return False
    pos = int(calendar.searchsorted(pd.Timestamp(as_of), side="right")) - 1
    lo = calendar[max(0, pos - POST_EARNINGS_SESSIONS)].date()
    return any(lo <= date.fromisoformat(str(a)[:10]) <= as_of for a in e["announced"])


def news_priority(tickers: list[str], post: dict[str, bool], max_calls: int) -> list[str]:
    """Post-earnings names first (mid caps included), then the large caps, up to `max_calls`."""
    first = [t for t in tickers if post.get(t)]
    rest = [t for t in U.LARGE_30 if t in tickers and t not in first]
    return (first + rest)[:max_calls]


async def run_daily_v2(
    *,
    ledger: Ledger,
    aux: AuxStore,
    fetch: Fetchers,
    as_of: date,
    tickers: list[str] | None = None,
    news_current: bool = False,
    news_max_calls: int = 30,
    collect_iv: bool = True,
) -> V2Report:
    rep = V2Report(as_of=as_of)
    tickers = [t.upper() for t in (tickers or U.all_tickers())]
    ts = pd.Timestamp(as_of)
    done = ledger.list_signals(start=as_of, end=as_of)
    already = {(r.ticker, r.source) for r in done.itertuples()}

    spy = norm_ohlcv(fetch.history(U.BENCHMARK))
    spy = spy[spy.index <= ts]
    if spy.empty or spy.index[-1] != ts:
        raise ValueError(f"no SPY bar for {as_of}")
    calendar = spy.index
    vix = sectors = None
    try:
        vix = norm_ohlcv(fetch.history(U.VIX))["close"]
        rep.aux["market_close"] = aux.add_closes(U.VIX, vix.iloc[-10:])
    except Exception as exc:
        log.warning("VIX fetch failed: %s", exc)
    sectors = {}
    for etf in U.SECTOR_ETFS:
        try:
            sectors[etf] = norm_ohlcv(fetch.history(etf))["close"]
            rep.aux["market_close"] = rep.aux.get("market_close", 0) + aux.add_closes(etf, sectors[etf].iloc[-10:])
        except Exception as exc:
            log.warning("sector %s fetch failed: %s", etf, exc)

    hist: dict[str, pd.DataFrame] = {}
    for t in tickers:
        try:
            h = norm_ohlcv(fetch.history(t))
            hist[t] = h[h.index <= ts]
        except Exception as exc:
            log.warning("history failed for %s: %s", t, exc)

    # ---- extra data (never blocks signals) ----
    if fetch.earnings:
        n = 0
        for t in hist:
            try:
                n += aux.add_earnings(t, fetch.earnings(t))
            except Exception as exc:
                log.warning("earnings fetch failed for %s: %s", t, exc)
        rep.aux["earnings"] = n
    if fetch.iv and collect_iv:
        n = 0
        for t in hist:
            try:
                n += int(aux.add_iv(t, as_of, fetch.iv(t, as_of)))
            except Exception as exc:
                log.debug("iv failed for %s: %s", t, exc)
        rep.aux["iv_snapshot"] = n

    post = {t: _post_earnings(aux, t, as_of, calendar) for t in hist}

    # ---- news_event (only while the news is current; 1 LLM call per ticker) ----
    news_meta: dict[str, dict] = {}
    if news_current and fetch.news:
        n_items = 0
        raw: dict[str, list[dict]] = {}
        for t in hist:
            try:
                raw[t] = fetch.news(t)
                n_items += aux.add_news(t, raw[t])
            except Exception as exc:
                log.warning("news fetch failed for %s: %s", t, exc)
        rep.aux["news_items"] = n_items
        if fetch.news_event:
            for t in news_priority(list(raw), post, news_max_calls):
                if (t, "news_event") in already:
                    continue
                try:
                    sig = await fetch.news_event(t, as_of, raw[t], post.get(t, False), hist[t]["close"], spy["close"])
                    ledger.record(sig)
                    news_meta[t] = sig.meta
                    rep.recorded["news_event"].append(t)
                except Exception as exc:
                    log.warning("news_event failed for %s: %s", t, exc)
                    rep.failed["news_event"].append(t)
    for r in done[done["source"] == "news_event"].itertuples():
        news_meta.setdefault(r.ticker, r.meta)

    # ---- quant_5d + plan ----
    feats = {t: compute_features(h, spy, vix, sectors.get(U.SECTOR_ETF.get(t, ""))) for t, h in hist.items() if len(h) > 260}
    labels = {t: tradable_forward_return(hist[t]) for t in feats}
    panel = build_panel(feats, labels)
    model = fit_as_of(panel, ts, calendar) if not panel.empty else None
    vix_now = float(vix.iloc[-1]) if vix is not None and len(vix) else None
    pending: dict[str, Signal] = {}
    for t, f in feats.items():
        if (t, "quant_5d") in already:
            continue
        if f.index[-1] != ts:  # no bar for this session: say so instead of dropping the name silently
            rep.failed["quant_5d"].append(t)
            continue
        if model is None:
            rep.failed["quant_5d"].append(t)
            continue
        try:
            row = f.iloc[-1]
            sig = quant5d_signal(t, as_of, row, model)
            liquid = bool(np.isfinite(row["dollar_vol20"]) and row["dollar_vol20"] >= U.MIN_DOLLAR_VOLUME)
            plan = make_plan(prob_up=sig.prob_up, ohlc=hist[t], feat=f, as_of=as_of,
                             next_earnings=_next_earnings(aux, t, as_of), vix=vix_now,
                             news=news_meta.get(t), liquid=liquid)
            pending[t] = sig.model_copy(update={"meta": {**sig.meta, "plan": plan.as_meta(), "cap": U.cap_bucket(t),
                                                         "sector": U.SECTOR_ETF.get(t)}})
        except Exception as exc:
            log.warning("quant_5d failed for %s: %s", t, exc)
            rep.failed["quant_5d"].append(t)
    # portfolio pick: max positions and sector cap, counting earlier picks that are still open
    buys = pd.DataFrame([{"ticker": t, "prob_up": s.prob_up, "size_pct": s.meta["plan"]["size_pct"]}
                         for t, s in pending.items() if s.meta["plan"]["action"] == "buy"])
    selected = set(pick_portfolio(buys, open_picks(ledger, calendar, as_of), U.SECTOR_ETF)) if not buys.empty else set()
    for t, sig in pending.items():
        plan = {**sig.meta["plan"], "selected": t in selected}
        ledger.record(sig.model_copy(update={"meta": {**sig.meta, "plan": plan}}))
        rep.recorded["quant_5d"].append(t)
        if plan["action"] == "buy":
            rep.plans_buy.append(t + ("*" if plan["selected"] else ""))

    # ---- follow_spy, earnings_drift ----
    try:
        fp = follow_spy_prob(spy["close"], as_of)
        for t in hist:
            if (t, "follow_spy") not in already:
                ledger.record(follow_spy_signal(t, as_of, fp))
                rep.recorded["follow_spy"].append(t)
    except Exception as exc:
        log.warning("follow_spy failed: %s", exc)
    from trading_sim.v2.collect import to_events

    for t, h in hist.items():
        if (t, "earnings_drift") in already:
            continue
        try:
            ev = to_events(t, aux.earnings(t))
            sig = signal_for(as_of, ev, h["close"], spy["close"], calendar) if ev else None
            if sig is not None:
                ledger.record(sig)
                rep.recorded["earnings_drift"].append(t)
        except Exception as exc:
            log.warning("earnings_drift failed for %s: %s", t, exc)
            rep.failed["earnings_drift"].append(t)

    # ---- combined_v2 ----
    today = ledger.list_signals(start=as_of, end=as_of)
    state = fit_state(ledger.list_outcomes(), as_of)
    from trading_sim.daily import _existing_signal

    for t in hist:
        if (t, "combined_v2") in already:
            continue
        ins = []
        for src in (Source.QUANT_5D, Source.NEWS_EVENT, Source.COUNCIL, Source.EARNINGS_DRIFT):
            if ((today["ticker"] == t) & (today["source"] == src.value)).any():
                ins.append(_existing_signal(today, t, src, as_of))
        try:
            c = combine_v2(ins, state)
            if c is not None:
                ledger.record(c)
                rep.recorded["combined_v2"].append(t)
        except Exception as exc:
            log.warning("combined_v2 failed for %s: %s", t, exc)
            rep.failed["combined_v2"].append(t)

    # ---- scoring ----
    rep.trades_scored = score_trades_due(ledger, hist, spy)
    from trading_sim.daily import score_due

    full = {**hist, U.BENCHMARK: spy}
    rep.scored = score_due(ledger, lambda t: full[t] if t in full else norm_ohlcv(fetch.history(t)))
    return rep


def open_picks(ledger: Ledger, calendar: pd.DatetimeIndex, as_of: date) -> dict[str, float]:
    """Selected buy plans from the last MAX_HOLD sessions (before as_of) whose trade has not
    finished yet: ticker -> size_pct. A plan whose trade exited counts as closed."""
    pos = int(calendar.searchsorted(pd.Timestamp(as_of), side="left"))
    lo = calendar[max(0, pos - MAX_HOLD)].date()
    sigs = ledger.list_signals(start=lo, end=as_of - timedelta(days=1), source=Source.QUANT_5D)
    done = ledger.list_trade_results()
    closed = set(done.loc[pd.to_datetime(done["exit_date"]).dt.date < as_of, "signal_id"]) if not done.empty else set()
    out: dict[str, float] = {}
    for r in sigs.itertuples():
        plan = (r.meta or {}).get("plan") or {}
        if plan.get("selected") and r.id not in closed:
            out[r.ticker] = float(plan.get("size_pct") or 0.0)
    return out


def score_trades_due(ledger: Ledger, hist: dict[str, pd.DataFrame], spy: pd.DataFrame,
                     now: datetime | None = None) -> int:
    """Simulate every quant_5d 'buy' plan without a trade result, if its trade has finished."""
    now = now or datetime.now(timezone.utc)
    spy_f = final_bars(spy, now)
    sigs = ledger.list_signals(source=Source.QUANT_5D)
    if sigs.empty:
        return 0
    have = set(ledger.list_trade_results()["signal_id"])
    n = 0
    for r in sigs.itertuples():
        plan = (r.meta or {}).get("plan") or {}
        if r.id in have or plan.get("action") != "buy" or r.ticker not in hist:
            continue
        # only finished bars (bug fix 2026-12-23: no scoring on a bar from a run during market hours)
        h = final_bars(hist[r.ticker], now)
        later = sigs[(sigs["ticker"] == r.ticker) & (sigs["as_of"] > r.as_of) & (sigs["prob_up"] < EXIT_PROB)]
        flips = {pd.Timestamp(d) for d in later["as_of"]}
        # The plan's ATR is in the prices of its own day. A split or dividend since then rescales the
        # adjusted history, so rescale the ATR with it (a 10:1 split would put the stop below zero).
        day = pd.Timestamp(r.as_of)
        k = float(h.loc[day, "close"]) / float(plan["entry"]) if day in h.index and plan.get("entry") else 1.0
        res = simulate_trade(h, day, atr=plan["atr"] * k, target_atr=plan["target_atr"],
                             stop_atr=plan["stop_atr"], max_hold=plan["max_hold_days"],
                             trail_after_atr=plan.get("trail_atr"), flip_dates=flips)
        if res is None:
            continue
        # every session from the signal day to the exit must be in the data (bug fix 2026-12-23:
        # a bar missing from Yahoo would otherwise shift the time stop by a session)
        gap = [x for x in sessions_between(day, res.exit_date) if x not in h.index]
        if gap or res.exit_date not in spy_f.index:
            log.warning("trade for %s %s waits: no bar for %s", r.ticker, r.as_of,
                        ", ".join(str(x.date()) for x in gap) or "SPY exit day")
            continue
        d = res.as_dict()
        try:
            s_in = float(spy_f.loc[res.entry_date, "open"])
            s_out = float(spy_f.loc[res.exit_date, "close"])
            d["spy_ret"] = s_out / s_in - 1.0
        except KeyError:
            d["spy_ret"] = None
        ledger.record_trade_result(int(r.id), d)
        n += 1
    return n

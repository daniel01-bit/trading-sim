"""Offline tests for the v2 sources (synthetic prices, fake LLM)."""

import asyncio
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from trading_sim.ledger import Ledger
from trading_sim.signals import Signal, Source
from trading_sim.v2 import universe as U
from trading_sim.v2.aux_store import AuxStore
from trading_sim.v2.baselines import follow_spy_prob, follow_spy_series
from trading_sim.v2.combine import CombinerState, Platt, cap_weights, combine_v2, fit_platt, fit_state
from trading_sim.v2.earnings import EarningsEvent, earnings_drift_signal, reaction_sessions, signal_for
from trading_sim.v2.features import MODEL_FEATURES, compute_features, tradable_forward_return
from trading_sim.v2.news_event import HeadlineEvent, NewsExtraction, prepare_items, run_news_event, score_events
from trading_sim.v2.planner import make_plan, pick_portfolio
from trading_sim.v2.quant5d import build_panel, fit_as_of, fit_logit, quant5d_signal, train_rows
from trading_sim.v2.trades import block_bootstrap_mean, equity_curve, rank_ic_by_date, simulate_trade


def synth(n=900, seed=0, drift=0.0004, start="2020-01-01"):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n)
    r = drift + 0.015 * rng.standard_normal(n)
    close = 100 * np.exp(np.cumsum(r))
    open_ = close * np.exp(0.003 * rng.standard_normal(n))
    high = np.maximum(open_, close) * (1 + np.abs(0.006 * rng.standard_normal(n)))
    low = np.minimum(open_, close) * (1 - np.abs(0.006 * rng.standard_normal(n)))
    vol = 1e6 * np.exp(0.3 * rng.standard_normal(n))
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": vol}, index=idx)


@pytest.fixture(scope="module")
def market():
    spy = synth(seed=1, drift=0.0003)
    tick = {f"T{i}": synth(seed=10 + i) for i in range(6)}
    vix = pd.Series(20 * np.exp(0.05 * np.random.default_rng(3).standard_normal(len(spy))), index=spy.index)
    return spy, tick, vix


def test_features_are_causal(market):
    spy, tick, vix = market
    df = tick["T0"]
    full = compute_features(df, spy, vix)
    cut = df.index[700]
    part = compute_features(df[df.index <= cut], spy[spy.index <= cut], vix[vix.index <= cut])
    cols = MODEL_FEATURES + ["atr14", "sma200"]
    a, b = full.loc[cut, cols].astype(float), part.loc[cut, cols].astype(float)
    assert np.allclose(a.fillna(-99), b.fillna(-99), atol=1e-9)


def test_label_is_next_open_to_close_t5(market):
    _, tick, _ = market
    df = tick["T1"]
    y = tradable_forward_return(df)
    i = 100
    assert y.iloc[i] == pytest.approx(df["close"].iloc[i + 5] / df["open"].iloc[i + 1] - 1)
    assert y.iloc[-5:].isna().all()


def test_logit_learns_a_planted_signal():
    rng = np.random.default_rng(0)
    X = pd.DataFrame(rng.standard_normal((4000, len(MODEL_FEATURES))), columns=MODEL_FEATURES)
    p = 1 / (1 + np.exp(-(0.2 + 1.5 * X["r1_z"])))
    y = (rng.random(4000) < p).astype(float)
    m = fit_logit(X, y)
    j = MODEL_FEATURES.index("r1_z") + 1
    assert m.coef[j] > 1.0 and abs(m.coef[1:]).argmax() == j - 1


def test_training_rows_are_purged(market):
    spy, tick, vix = market
    feats = {t: compute_features(d, spy, vix) for t, d in tick.items()}
    labels = {t: tradable_forward_return(tick[t]) for t in tick}
    panel = build_panel(feats, labels)
    cal = spy.index
    as_of = cal[800]
    rows = train_rows(panel, as_of, cal)
    assert rows["date"].max() <= cal[795]
    m = fit_as_of(panel, as_of, cal)
    assert m is not None and m.n_train >= 2000
    sig = quant5d_signal("T0", as_of.date(), feats["T0"].loc[as_of], m)
    assert sig.source is Source.QUANT_5D and 0.05 <= sig.prob_up <= 0.95


def test_follow_spy(market):
    spy, _, _ = market
    d = spy.index[300]
    p = follow_spy_prob(spy["close"], d.date())
    assert 0.45 <= p <= 0.65
    assert follow_spy_series(spy["close"]).loc[d] == pytest.approx(p)


def test_earnings_reaction_windows():
    cal = pd.bdate_range("2024-01-01", periods=30)
    ny = __import__("zoneinfo").ZoneInfo("America/New_York")
    after = datetime(2024, 1, 10, 16, 5, tzinfo=ny)
    before = datetime(2024, 1, 10, 7, 0, tzinfo=ny)
    unknown = datetime(2024, 1, 10)
    assert reaction_sessions(after, cal) == [pd.Timestamp("2024-01-11")]
    assert reaction_sessions(before, cal) == [pd.Timestamp("2024-01-10")]
    assert reaction_sessions(unknown, cal) == [pd.Timestamp("2024-01-10"), pd.Timestamp("2024-01-11")]


def test_earnings_drift_follows_the_move(market):
    spy, tick, _ = market
    df = tick["T2"].copy()
    d = df.index[400]
    df.loc[d:, ["open", "high", "low", "close"]] *= 1.10  # +10% jump on the reaction day
    ev = EarningsEvent("T2", datetime.combine((d - pd.offsets.BDay(1)).date(), datetime.min.time()).replace(hour=16, minute=30, tzinfo=__import__("zoneinfo").ZoneInfo("America/New_York")))
    s = earnings_drift_signal(ev, df["close"], spy["close"], spy.index)
    assert s.as_of == d.date() and s.prob_up > 0.6
    assert signal_for(d.date(), [ev], df["close"], spy["close"], spy.index) is not None
    assert signal_for((d + pd.offsets.BDay(1)).date(), [ev], df["close"], spy["close"], spy.index) is None


def _bars(rows):
    idx = pd.bdate_range("2024-01-01", periods=len(rows))
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)


def test_triple_barrier_target_stop_time_and_gap():
    base = [(100, 101, 99, 100)]
    # target: entry 100 (open day 1), ATR 1, target +2 -> 102
    tr = simulate_trade(_bars(base + [(100, 101, 99.5, 100.5), (100.5, 102.5, 100, 102)] + base * 5),
                        pd.Timestamp("2024-01-01"), atr=1, target_atr=2, stop_atr=1, max_hold=5, trail_after_atr=None)
    assert tr.exit_reason == "target" and tr.exit_px == 102 and tr.hold_days == 2
    # both touched the same day -> stop
    tr = simulate_trade(_bars(base + [(100, 103, 98, 100)] + base * 5), pd.Timestamp("2024-01-01"),
                        atr=1, target_atr=2, stop_atr=1, max_hold=5, trail_after_atr=None)
    assert tr.exit_reason == "stop" and tr.r_multiple < -1
    # gap below stop -> exit at the open
    tr = simulate_trade(_bars(base + [(100, 100.5, 99.5, 100), (97, 97.5, 96, 97)] + base * 5),
                        pd.Timestamp("2024-01-01"), atr=1, target_atr=2, stop_atr=1, max_hold=5, trail_after_atr=None)
    assert tr.exit_reason == "stop" and tr.exit_px == 97
    # time
    tr = simulate_trade(_bars(base * 8), pd.Timestamp("2024-01-01"), atr=1, target_atr=2, stop_atr=2, max_hold=3, trail_after_atr=None)
    assert tr.exit_reason == "time" and tr.hold_days == 3
    # unfinished -> None
    assert simulate_trade(_bars(base * 3), pd.Timestamp("2024-01-01"), atr=1, target_atr=5, stop_atr=5, max_hold=10, trail_after_atr=None) is None


def test_trailing_stop_moves_to_break_even():
    rows = [(100, 101, 99, 100), (100, 101.2, 99.8, 101), (101, 101.1, 99.9, 100)] + [(100, 100, 100, 100)] * 5
    tr = simulate_trade(_bars(rows), pd.Timestamp("2024-01-01"), atr=1, target_atr=3, stop_atr=1.5, max_hold=6,
                        trail_after_atr=1.0)
    assert tr.exit_reason == "trail" and tr.exit_px == 100


def test_flip_exit():
    rows = [(100, 100.5, 99.5, 100)] * 8
    tr = simulate_trade(_bars(rows), pd.Timestamp("2024-01-01"), atr=1, target_atr=3, stop_atr=3, max_hold=6,
                        flip_dates={pd.Timestamp("2024-01-03")})
    assert tr.exit_reason == "flip" and tr.exit_date == pd.Timestamp("2024-01-04")


def test_plan_rules(market):
    spy, tick, vix = market
    df = tick["T3"]
    f = compute_features(df, spy, vix)
    d = f.index[[i for i in range(400, 800) if f["close"].iloc[i] > f["sma200"].iloc[i]][0]]
    p = make_plan(prob_up=0.6, ohlc=df, feat=f, as_of=d.date())
    assert p.action == "buy" and p.stop < p.entry < p.target_lo <= p.target_hi
    assert 0 < p.size_pct <= 0.10
    assert make_plan(prob_up=0.5, ohlc=df, feat=f, as_of=d.date()).action == "no_buy"
    e = make_plan(prob_up=0.6, ohlc=df, feat=f, as_of=d.date(), next_earnings=d.date() + timedelta(days=5))
    assert e.action == "no_buy" and "earnings_in_5d" in e.risk_flags
    v = make_plan(prob_up=0.6, ohlc=df, feat=f, as_of=d.date(), news={"veto": True})
    assert v.action == "no_buy" and "news_veto" in v.risk_flags
    keys = {"action", "entry", "target_lo", "target_hi", "stop", "trail_atr", "max_hold_days", "exit_rules", "risk_flags", "size_pct"}
    assert keys <= set(p.as_meta())


def test_plan_does_not_peek(market):
    spy, tick, vix = market
    df = tick["T4"]
    f = compute_features(df, spy, vix)
    d = f.index[600]
    a = make_plan(prob_up=0.6, ohlc=df, feat=f, as_of=d.date())
    b = make_plan(prob_up=0.6, ohlc=df[df.index <= d], feat=f[f.index <= d], as_of=d.date())
    assert a.as_meta() == b.as_meta()


def test_pick_portfolio_sector_cap():
    c = pd.DataFrame({"ticker": ["AAPL", "MSFT", "NVDA", "JPM"], "prob_up": [0.7, 0.69, 0.68, 0.6], "size_pct": [0.1] * 4})
    picked = pick_portfolio(c, {"AVGO": 0.1}, U.SECTOR_ETF)
    assert picked == ["AAPL", "MSFT", "JPM"]  # XLK reaches the 30% cap after MSFT


def test_cap_weights():
    assert cap_weights({"a": 1.0}) == {"a": 0.7}
    w = cap_weights({"a": 0.9, "b": 0.1})
    assert w["a"] == pytest.approx(0.7) and w["b"] == pytest.approx(0.3)


def _sig(src, p, meta=None):
    return Signal(ticker="AAPL", as_of=date(2026, 12, 14), source=src, prob_up=p, meta=meta or {})


def test_combine_v2_logodds_and_abstain():
    st = CombinerState(date(2026, 12, 1), {}, {"quant_5d": 0.5, "news_event": 0.5}, {})
    c = combine_v2([_sig(Source.QUANT_5D, 0.6), _sig(Source.NEWS_EVENT, 0.5, {"abstain": True})], st)
    assert c.meta["prior_weight"] == pytest.approx(0.3)
    assert 0.5 < c.prob_up < 0.6
    both = combine_v2([_sig(Source.QUANT_5D, 0.6), _sig(Source.NEWS_EVENT, 0.6)], st)
    assert both.prob_up == pytest.approx(0.6, abs=1e-3)
    assert combine_v2([_sig(Source.NEWS_EVENT, 0.5, {"abstain": True})], st) is None


def test_platt_recovers_overconfidence():
    rng = np.random.default_rng(0)
    true = rng.uniform(0.3, 0.7, 5000)
    y = (rng.random(5000) < true).astype(float)
    over = 1 / (1 + np.exp(-3 * np.log(true / (1 - true))))  # 3x too confident
    pl = fit_platt(over, y)
    assert 0.2 < pl.b < 0.5


def test_fit_state_uses_only_past_months():
    out = pd.DataFrame({"source": ["quant_5d"] * 400 + ["always_up"] * 400,
                        "as_of": [date(2026, 11, 15)] * 400 + [date(2026, 11, 15)] * 400,
                        "scored_at": ["2026-11-25 00:00:00"] * 800,
                        "prob_up": [0.6] * 400 + [0.55] * 400, "realized_return": [0.01] * 800,
                        "brier": [0.16] * 400 + [0.2025] * 400})
    st = fit_state(out, date(2026, 12, 10))
    assert "quant_5d" in st.calib and st.weights["quant_5d"] == pytest.approx(1.0)
    st2 = fit_state(out, date(2026, 11, 20))  # same month: nothing usable yet
    assert st2.calib == {}


NOW = datetime(2026, 12, 14, 22, 0, tzinfo=timezone.utc)
ITEMS = [
    {"title": "Acme beats estimates, raises guidance", "publisher": "Reuters", "published_at": "2026-12-14T21:00:00Z"},
    {"title": "Acme beats, raises outlook", "publisher": "Motley Fool", "published_at": "2026-12-14T21:30:00Z"},
    {"title": "5 reasons you must buy Acme", "publisher": "Blog", "published_at": "2026-12-14T20:00:00Z"},
    {"title": "Old news", "publisher": "Reuters", "published_at": "2026-11-01T20:00:00Z"},
    {"title": "From the future", "publisher": "Reuters", "published_at": "2026-12-15T20:00:00Z"},
]


def test_prepare_items_drops_clickbait_old_and_future():
    items = prepare_items(ITEMS, NOW)
    assert [i["title"] for i in items] == ["Acme beats, raises outlook", "Acme beats estimates, raises guidance"]
    assert items[1]["tier"] == 1


def test_score_and_signal_post_earnings():
    items = prepare_items(ITEMS, NOW)
    evs = [HeadlineEvent(index=1, event_type="guidance", direction=1, severity=3, is_new=True, surprise=True),
           HeadlineEvent(index=0, event_type="guidance", direction=1, severity=3, is_new=False, surprise=True)]
    s1, _ = score_events(evs, items, NOW, post_earnings=False)
    s2, sc = score_events(evs, items, NOW, post_earnings=True)
    assert s2 == pytest.approx(1.5 * s1, rel=1e-3) and s1 > 0


class FakeLLM:
    model_name = "fake"

    def __init__(self, events):
        self.events, self.calls, self.usage = events, 0, {"calls": 0}

    async def generate_structured(self, *, system_prompt, user_prompt, response_schema, temperature=0.4):
        self.calls += 1
        self.usage["calls"] += 1
        return NewsExtraction(events=self.events)


def test_news_event_abstains_without_material_news():
    llm = FakeLLM([HeadlineEvent(index=0, event_type="other", direction=1, severity=1, is_new=True, surprise=False)])
    sig = asyncio.run(run_news_event(llm, "ACME", date(2026, 12, 14), ITEMS, NOW))
    assert sig.meta["abstain"] and sig.prob_up == 0.5 and llm.calls == 1


def test_news_event_veto_and_exit():
    items = [{"title": f"Acme fraud probe {i}", "publisher": "Reuters", "published_at": "2026-12-14T21:00:00Z"} for i in range(2)]
    llm = FakeLLM([HeadlineEvent(index=i, event_type="legal_regulatory", direction=-1, severity=3, is_new=True, surprise=True) for i in range(2)])
    sig = asyncio.run(run_news_event(llm, "ACME", date(2026, 12, 14), items, NOW))
    assert sig.prob_up < 0.4 and sig.meta["veto"] and sig.meta["exit"]


def test_no_llm_call_without_headlines():
    llm = FakeLLM([])
    sig = asyncio.run(run_news_event(llm, "ACME", date(2026, 12, 14), [], NOW))
    assert llm.calls == 0 and sig.meta["abstain"]


def test_aux_store_first_write_wins(tmp_path):
    a = AuxStore(tmp_path / "aux.db")
    a.add_earnings("AAPL", [{"announced": "2026-10-30T16:30:00-04:00", "time_known": True, "eps_estimate": 1.0}])
    a.add_earnings("AAPL", [{"announced": "2026-10-30T16:30:00-04:00", "time_known": True, "eps_estimate": 9.0,
                             "eps_actual": 1.2, "surprise_pct": 20.0}])
    e = a.earnings("AAPL")
    assert len(e) == 1 and e["eps_estimate"].iloc[0] == 1.0 and e["eps_actual"].iloc[0] == 1.2
    assert a.add_iv("AAPL", date(2026, 12, 14), {"atm_iv_call": 0.3})
    assert not a.add_iv("AAPL", date(2026, 12, 14), {"atm_iv_call": 0.9})


def test_block_bootstrap_and_ic():
    m, lo, hi = block_bootstrap_mean(pd.Series(np.random.default_rng(0).normal(0.1, 1, 500)))
    assert lo < m < hi
    df = pd.DataFrame({"as_of": [1] * 20, "prob_up": np.arange(20), "realized_return": np.arange(20)})
    assert rank_ic_by_date(df).iloc[0] == pytest.approx(1.0)
    assert equity_curve(pd.Series([0.1, -0.5, 0.2]))["drawdown"].min() == pytest.approx(-0.5)


def test_trade_results_table(tmp_path):
    led = Ledger(tmp_path / "l.db")
    sid = led.record(_sig(Source.QUANT_5D, 0.6, {"plan": {"action": "buy"}}))
    led.record_trade_result(sid, {"entry_date": "2026-12-15", "entry_px": 100, "exit_date": "2026-12-18", "exit_px": 102,
                                  "exit_reason": "target", "ret": 0.018, "r_multiple": 1.2, "hold_days": 4})
    t = led.list_trade_results()
    assert len(t) == 1 and t["ticker"].iloc[0] == "AAPL" and t["exit_reason"].iloc[0] == "target"


# ---- end to end -----------------------------------------------------------------------------

from trading_sim.v2 import backtest as B  # noqa: E402
from trading_sim.v2.daily import Fetchers, run_daily_v2  # noqa: E402


def _universe(n=1000, start="2014-01-01"):
    spy = synth(n, seed=1, drift=0.0003, start=start)
    names = U.LARGE_30[:4] + U.MID_40[:4]
    hist = {t: synth(n, seed=20 + i, start=start) for i, t in enumerate(names)}
    for h in hist.values():
        h["volume"] *= 10  # liquid
    vix = pd.Series(20.0, index=spy.index)
    return spy, hist, vix


def test_backtest_smoke():
    spy, hist, vix = _universe()
    data = B.Data(hist=hist, spy=spy, vix=vix, sectors={}, earnings={})
    preds, feats = B.predictions(data)
    assert set(preds["source"]) >= {"quant_5d", "always_up", "random", "follow_spy", "reversal"}
    assert preds["as_of"].min() >= B.TEST_START
    sc = B.add_scores(preds)
    dt = B.direction_table(sc)
    au = dt[dt["source"] == "always_up"].iloc[0]
    assert au["bss_vs_always_up"] == pytest.approx(0.0)
    cs = B.cross_section_table(sc, sources=("quant_5d",))
    assert not cs.empty
    tr, daily = B.simulate_portfolio(data, sc, feats)
    assert len(daily) > 0
    stats = B.portfolio_stats(daily, spy, tr)
    assert "cagr" in stats


def test_run_daily_v2_end_to_end(tmp_path):
    spy, hist, vix = _universe(n=1300, start="2020-01-01")
    as_of = spy.index[-1].date()
    allh = {**hist, "SPY": spy, U.VIX: pd.DataFrame({"open": vix, "high": vix, "low": vix, "close": vix, "volume": 0.0})}

    def history(t):
        if t not in allh:
            raise ValueError("unknown")
        return allh[t]

    news_items = [{"title": "Big beat", "publisher": "Reuters", "published_at": (datetime.combine(as_of, datetime.min.time(), timezone.utc) + timedelta(hours=21)).isoformat(),
                   "summary": "", "url": "", "tier": 1}]
    calls = []

    async def news_event(t, d, items, post, close, spy_close):
        calls.append(t)
        llm = FakeLLM([HeadlineEvent(index=0, event_type="earnings", direction=1, severity=3, is_new=True, surprise=True)])
        return await run_news_event(llm, t, d, items, datetime.combine(as_of, datetime.min.time(), timezone.utc) + timedelta(hours=22),
                                    post_earnings=post, close=close, spy=spy_close)

    led, aux = Ledger(tmp_path / "l.db"), AuxStore(tmp_path / "a.db")
    fetch = Fetchers(history=history, earnings=lambda t: [], news=lambda t: news_items, news_event=news_event)
    rep = asyncio.run(run_daily_v2(ledger=led, aux=aux, fetch=fetch, as_of=as_of, tickers=list(hist),
                                   news_current=True, news_max_calls=3))
    assert len(rep.recorded["quant_5d"]) == len(hist)
    assert len(rep.recorded["follow_spy"]) == len(hist)
    assert len(calls) == 3 and len(rep.recorded["news_event"]) == 3
    assert len(rep.recorded["combined_v2"]) == len(hist)
    q = led.list_signals(source=Source.QUANT_5D)
    assert all("plan" in m for m in q["meta"])
    # a repeat run adds nothing and makes no LLM calls
    rep2 = asyncio.run(run_daily_v2(ledger=led, aux=aux, fetch=fetch, as_of=as_of, tickers=list(hist),
                                    news_current=True, news_max_calls=3))
    assert not any(rep2.recorded.values()) and len(calls) == 3


def test_trade_scoring_after_the_fact(tmp_path):
    from trading_sim.v2.daily import score_trades_due

    spy, hist, _ = _universe(n=600, start="2022-01-01")
    t = list(hist)[0]
    d = hist[t].index[500]
    led = Ledger(tmp_path / "l.db")
    plan = {"action": "buy", "atr": 1.0, "target_atr": 2.0, "stop_atr": 1.0, "max_hold_days": 10, "trail_atr": 1.5}
    led.record(Signal(ticker=t, as_of=d.date(), source=Source.QUANT_5D, prob_up=0.6, meta={"plan": plan}))
    assert score_trades_due(led, hist, spy) == 1
    assert score_trades_due(led, hist, spy) == 0


def test_daily_picks_at_most_ten(tmp_path):
    spy, hist, vix = _universe(n=1300, start="2020-01-01")
    as_of = spy.index[-1].date()
    allh = {**hist, "SPY": spy}
    led, aux = Ledger(tmp_path / "l.db"), AuxStore(tmp_path / "a.db")
    asyncio.run(run_daily_v2(ledger=led, aux=aux, fetch=Fetchers(history=lambda t: allh[t]), as_of=as_of, tickers=list(hist)))
    plans = [m["plan"] for m in led.list_signals(source=Source.QUANT_5D)["meta"]]
    assert all("selected" in p for p in plans)
    assert sum(p["selected"] for p in plans) <= 10
    assert all(p["action"] == "buy" for p in plans if p["selected"])


# ---- review follow-ups (2026-12-13) ---------------------------------------------------------

from trading_sim.v2.trades import bootstrap_p_positive, holm  # noqa: E402


def test_holm_counts_untested_tries():
    adj = holm({"a": 0.01, "b": 0.04}, m=10)
    assert adj["a"] == pytest.approx(0.10) and adj["b"] == pytest.approx(0.36)
    assert holm({"a": 0.01}, m=1)["a"] == pytest.approx(0.01)


def test_bootstrap_p():
    rng = np.random.default_rng(0)
    assert bootstrap_p_positive(pd.Series(rng.normal(0.5, 1, 400))) < 0.01
    assert bootstrap_p_positive(pd.Series(rng.normal(-0.5, 1, 400))) > 0.9


def test_spy_overlay_uses_only_past_closes():
    spy, _, _ = _universe(n=600)
    a = B.spy_overlay(spy, "spy_sma200")
    cut = spy.index[400]
    b = B.spy_overlay(spy[spy.index <= cut], "spy_sma200")
    common = b.index.intersection(a.index)
    assert np.allclose(a.loc[common, "exposure"], b.loc[common, "exposure"])
    assert np.allclose(a.loc[common, "ret"], b.loc[common, "ret"])
    v = B.spy_overlay(spy, "spy_vol_target")
    assert v["exposure"].between(0, 1).all()


def test_spy_overlay_cash_when_below_sma():
    idx = pd.bdate_range("2020-01-01", periods=400)
    close = pd.Series(np.r_[np.linspace(100, 200, 300), np.linspace(200, 100, 100)], index=idx)
    spy = pd.DataFrame({"open": close, "high": close, "low": close, "close": close, "volume": 1.0})
    o = B.spy_overlay(spy, "spy_sma200", cost_per_side=0.0)
    assert o["exposure"].iloc[-1] == 0 and o["ret"].iloc[-1] == 0
    assert o["exposure"].iloc[50] == 1


def test_long_only_net_subtracts_round_trip():
    rows = []
    for d in range(30):
        for i in range(10):
            rows.append({"source": "x", "as_of": d, "prob_up": i, "realized_return": 0.01 * (i == 9), "spy_return": 0.0})
    r = B.long_only_net(pd.DataFrame(rows), "x", cost_per_side=0.003)
    assert r["top_minus_universe_gross"] == pytest.approx(0.005 - 0.001)
    assert r["top_minus_universe_net"] == pytest.approx(0.004 - 0.006)


def test_backtest_short_excess_uses_short_spy():
    p = pd.DataFrame({"prob_up": [0.3], "realized_return": [-0.04], "spy_return": [-0.04]})
    assert B.add_scores(p)["excess"].iloc[0] == pytest.approx(-B.COST)


# ---- second review (docs/v2-design.md s.10): 20-seed control, dataset hash + snapshot ----

def _small_data():
    from datetime import datetime
    from trading_sim.v2.earnings import EarningsEvent
    spy, hist, vix = _universe()
    t0 = next(iter(hist))
    earn = {t0: [EarningsEvent(t0, datetime(2018, 1, 25, 0, 0), 1.0, 1.1, 10.0),
                 EarningsEvent(t0, datetime.fromisoformat("2019-04-25T16:00:00-04:00"), None, None, None)]}
    sectors = {U.SECTOR_ETFS[0]: spy["close"] * 0.5}
    return B.Data(hist=hist, spy=spy, vix=vix, sectors=sectors, earnings=earn)


def test_snapshot_round_trip_keeps_the_hash(tmp_path):
    data = _small_data()
    extra = {"SPY_LONG": data.spy}
    B.save_snapshot(data, tmp_path / "snap", extra)
    d1, x1 = B.load_snapshot(tmp_path / "snap", extra_names=("SPY_LONG",))
    fp1 = B.dataset_fingerprint(d1, x1)
    B.save_snapshot(d1, tmp_path / "snap2", x1)
    d2, x2 = B.load_snapshot(tmp_path / "snap2", extra_names=("SPY_LONG",))
    assert B.dataset_fingerprint(d2, x2) == fp1
    assert set(d1.hist) == set(data.hist) and set(d1.sectors) == set(data.sectors) and set(x1) == {"SPY_LONG"}
    assert [e.when for e in d1.earnings[next(iter(data.earnings))]] == [e.when for e in next(iter(data.earnings.values()))]
    # the rounded snapshot equals the raw data to 6 decimals, so the hash of raw data matches too
    assert B.dataset_fingerprint(data, extra)["sha256"] == fp1["sha256"]


def test_hash_changes_when_one_price_changes():
    data = _small_data()
    fp = B.dataset_fingerprint(data)
    t = next(iter(data.hist))
    data.hist[t].iloc[500, data.hist[t].columns.get_loc("close")] += 0.01
    fp2 = B.dataset_fingerprint(data)
    assert fp2["sha256"] != fp["sha256"]
    assert [k for k in fp["series"] if fp["series"][k] != fp2["series"][k]] == [t]


def test_control_distribution_and_compare():
    data = _small_data()
    preds, feats = B.predictions(data)
    sc = B.add_scores(preds)
    ctl = B.control_distribution(data, sc, feats, seeds=(1, 2, 3))
    assert list(ctl["seed"]) == [1, 2, 3]
    again = B.control_distribution(data, sc, feats, seeds=(2,))
    assert again.iloc[0]["cagr"] == pytest.approx(ctl.iloc[1]["cagr"])  # a seed always gives the same control
    cmp = B.compare_to_controls({"cagr": 1.0, "sharpe": -99.0, "max_drawdown": 0.0, "expectancy_r": 0.0,
                                 "mean_ret": 0.0, "n_trades": 0}, ctl)
    row = cmp.set_index("metric")
    assert row.loc["cagr", "seeds_at_least_quant"] == 0      # nobody reaches 100% a year
    assert row.loc["sharpe", "seeds_at_least_quant"] == 3
    assert row.loc["cagr", "p10"] <= row.loc["cagr", "median"] <= row.loc["cagr", "p90"]

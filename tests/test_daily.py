import asyncio
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trading_sim.daily import council_signal, horizon_return, quant_signal, run_daily, weight_to_prob
from trading_sim.ledger import Ledger
from trading_sim.signals import Signal, Source

sys.path.insert(0, str(Path(__file__).parent / "council"))
sys.path.insert(0, str(Path(__file__).parent / "quant"))
from test_orchestrator import MockCouncilLLMClient, _sample_market_context  # noqa: E402
from test_quant_v5 import _make_synthetic_ohlcv  # noqa: E402

from trading_sim.council.orchestrator import CouncilOrchestrator  # noqa: E402


def _ohlcv(mode="uptrend", n=260):
    return _make_synthetic_ohlcv(n, mode)


def _frame(ohlcv):
    return pd.DataFrame({"open": (ohlcv["high"] + ohlcv["low"]) / 2, "close": ohlcv["close"]})


def _council_record(tmp_path, ticker="NVDA"):
    orch = CouncilOrchestrator(
        llm_client=MockCouncilLLMClient(delay_seconds=0.0),
        data_fetcher=lambda t: _sample_market_context(t),
        history_dir=tmp_path,
        scoreboard_path=tmp_path / "sb.json",
    )
    return asyncio.run(orch.run_simulation(ticker, debate_rounds=1, enable_counterfactual_lab=False, save_to_disk=False))


def test_weight_to_prob_is_bounded():
    assert weight_to_prob(0.0) == 0.25
    assert weight_to_prob(1.0) == 0.75
    assert weight_to_prob(0.5) == 0.5
    assert weight_to_prob(7) == 0.75


def test_quant_signal_from_synthetic_prices():
    o = _ohlcv("uptrend")
    as_of = o["close"].index[-1].date()
    s = quant_signal("nvda", as_of, o, _ohlcv("uptrend")["close"])
    assert s.source is Source.QUANT and s.ticker == "NVDA"
    assert 0.25 <= s.prob_up <= 0.75
    assert s.meta["strategy"] in s.meta["strategy_probs"]
    assert s.prob_up == s.meta["strategy_probs"][s.meta["strategy"]]


def test_council_signal_uses_final_votes(tmp_path):
    rec = _council_record(tmp_path)
    s = council_signal(rec, date(2026, 12, 1))
    expected = sum(v.prob_up_5d for v in rec.stage3_votes) / (100 * len(rec.stage3_votes))
    assert s.prob_up == pytest.approx(expected)
    assert len(s.meta["votes"]) == len(rec.stage3_votes)
    assert {v["vote"] for v in s.meta["votes"]} <= {"up", "down", "flat"}


def test_horizon_return_needs_the_full_horizon():
    idx = pd.bdate_range("2026-11-02", periods=8)
    closes = pd.Series(np.arange(100.0, 108.0), index=idx)
    assert horizon_return(closes, date(2026, 11, 2), 5) == pytest.approx(105 / 100 - 1)
    assert horizon_return(closes, date(2026, 11, 6), 5) is None  # only 3 bars after
    assert horizon_return(closes, date(2026, 11, 1), 5) is None  # not a trading day


def test_run_daily_records_three_sources_then_scores(tmp_path):
    ohlcv = _ohlcv("uptrend")
    idx = ohlcv["close"].index
    as_of = idx[-10].date()  # leave 9 later bars so the 5-day horizon is known
    cut = {k: v.loc[: idx[-10]] for k, v in ohlcv.items()}
    rec = _council_record(tmp_path)

    async def fake_council(ticker):
        return rec

    led = Ledger(tmp_path / "ledger.db")
    report = asyncio.run(
        run_daily(
            ledger=led,
            tickers=["NVDA"],
            as_of=as_of,
            get_ohlcv=lambda t: cut,
            get_prices=lambda t: _frame(ohlcv),
            run_council=fake_council,
        )
    )
    assert {k: v for k, v in report.recorded.items() if v} == {
        "council": ["NVDA"], "quant": ["NVDA"], "combined": ["NVDA"], "random": ["NVDA"], "always_up": ["NVDA"]}
    assert report.scored == 5
    assert len(led.list_outcomes()) == 5

    # a second run on the same day records nothing new and does not call the council again
    async def boom(ticker):
        raise AssertionError("council must not run twice for the same day")

    again = asyncio.run(
        run_daily(ledger=led, tickers=["NVDA"], as_of=as_of, get_ohlcv=lambda t: cut,
                  get_prices=lambda t: _frame(ohlcv), run_council=boom)
    )
    assert again.recorded["council"] == [] and again.scored == 0


def test_run_daily_without_council_records_quant_only(tmp_path):
    ohlcv = _ohlcv("sideways")
    led = Ledger()
    report = asyncio.run(
        run_daily(ledger=led, tickers=["AAPL"], as_of=ohlcv["close"].index[-1].date(),
                  get_ohlcv=lambda t: ohlcv, get_prices=lambda t: _frame(ohlcv), run_council=None)
    )
    assert report.recorded["quant"] == ["AAPL"] and report.recorded["combined"] == []
    assert report.scored == 0  # horizon not reached yet


def test_quant_signal_ignores_bars_after_as_of():
    o = _ohlcv("uptrend")
    as_of = o["close"].index[-20].date()
    base = quant_signal("NVDA", as_of, {k: v.iloc[:-19] for k, v in o.items()}, o["close"].iloc[:-19])
    future = {k: v.copy() for k, v in o.items()}
    future["close"].iloc[-19:] = future["close"].iloc[-19:] * 0.5  # a crash after as_of
    same = quant_signal("NVDA", as_of, future, future["close"])
    assert same.prob_up == base.prob_up and same.meta == base.meta


def test_baselines_are_deterministic_and_bounded():
    from trading_sim.daily import ALWAYS_UP_PROB, baseline_signals

    a = baseline_signals("nvda", date(2026, 12, 1))
    b = baseline_signals("NVDA", date(2026, 12, 1))
    assert [s.prob_up for s in a] == [s.prob_up for s in b]
    rnd, up = a
    assert rnd.source is Source.RANDOM and 0.25 <= rnd.prob_up <= 0.75
    assert up.source is Source.ALWAYS_UP and up.prob_up == ALWAYS_UP_PROB and up.direction.value == "up"
    other = baseline_signals("NVDA", date(2026, 12, 2))[0]
    assert other.prob_up != rnd.prob_up


def test_council_runs_only_on_council_tickers_and_logs_usage(tmp_path):
    ohlcv = _ohlcv("uptrend")
    as_of = ohlcv["close"].index[-1].date()
    rec = _council_record(tmp_path)
    usage = {"calls": 0, "prompt_tokens": 0, "output_tokens": 0}
    seen = []

    async def fake_council(ticker):
        seen.append(ticker)
        usage["calls"] += 3
        usage["prompt_tokens"] += 1000
        usage["output_tokens"] += 200
        return rec

    led = Ledger()
    report = asyncio.run(
        run_daily(ledger=led, tickers=["AAPL", "MSFT"], council_tickers=["NVDA"], as_of=as_of,
                  get_ohlcv=lambda t: ohlcv, get_prices=lambda t: _frame(ohlcv),
                  run_council=fake_council, llm_usage=lambda: usage)
    )
    assert seen == ["NVDA"]
    assert report.recorded["quant"] == ["AAPL", "MSFT", "NVDA"]
    assert report.recorded["random"] == report.recorded["always_up"] == ["AAPL", "MSFT", "NVDA"]
    assert report.recorded["council"] == report.recorded["combined"] == ["NVDA"]
    assert report.llm_usage == {"calls": 3, "prompt_tokens": 1000, "output_tokens": 200}
    council = led.list_signals(source="council")
    assert council.iloc[0]["meta"]["llm_usage"]["prompt_tokens"] == 1000


def test_combined_uses_quant_already_in_ledger(tmp_path):
    ohlcv = _ohlcv("uptrend")
    as_of = ohlcv["close"].index[-1].date()
    led = Ledger()
    led.record(Signal(ticker="NVDA", as_of=as_of, source=Source.QUANT, prob_up=0.3))  # earlier run
    rec = _council_record(tmp_path)

    async def fake_council(ticker):
        return rec

    report = asyncio.run(
        run_daily(ledger=led, tickers=["NVDA"], as_of=as_of, get_ohlcv=lambda t: ohlcv,
                  get_prices=lambda t: _frame(ohlcv), run_council=fake_council)
    )
    assert report.recorded["quant"] == [] and report.recorded["combined"] == ["NVDA"]
    comb = led.list_signals(source="combined").iloc[0]
    assert comb["meta"]["quant_prob"] == 0.3


def test_tradable_return_enters_at_next_open():
    from trading_sim.daily import tradable_return

    idx = pd.bdate_range("2026-11-02", periods=8)
    px = pd.DataFrame({"Open": np.arange(200.0, 208.0), "Close": np.arange(100.0, 108.0)}, index=idx)
    # as_of 11-02 (i=0): entry = open of 11-03 (201), exit = close of 11-09 (i=5, 105)
    assert tradable_return(px, date(2026, 11, 2), 5) == pytest.approx(105 / 201 - 1)
    assert tradable_return(px, date(2026, 11, 6), 5) is None
    assert tradable_return(px["Close"], date(2026, 11, 2), 5) is None  # no opens -> not scored


def test_score_relative_to_spy():
    from trading_sim.evaluation.scoring import score

    sig = Signal(ticker="NVDA", as_of=date(2026, 12, 1), source=Source.QUANT, prob_up=0.7)
    o = score(sig, 0.01, 0.02, cc_return=0.03, spy_cc_return=0.02)
    assert o.up and o.hit is True       # stock rose
    assert o.beat_spy is False and o.hit_vs_spy is False  # but lagged SPY
    assert o.brier_vs_spy == pytest.approx(0.49)
    assert o.cc_return == 0.03


def test_old_ledger_gets_new_outcome_columns(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE outcomes (signal_id INTEGER PRIMARY KEY, realized_return REAL NOT NULL,"
        " spy_return REAL NOT NULL, up INTEGER NOT NULL, brier REAL NOT NULL, hit INTEGER,"
        " excess_return REAL NOT NULL, scored_at TEXT NOT NULL DEFAULT (datetime('now')));"
    )
    con.close()
    led = Ledger(path)
    cols = {r["name"] for r in led.conn.execute("PRAGMA table_info(outcomes)")}
    assert {"beat_spy", "brier_vs_spy", "hit_vs_spy", "cc_return", "spy_cc_return"} <= cols


def test_reversal_and_news_split_differ_only_on_news_days():
    from datetime import datetime, timezone

    from trading_sim.strategies.reversal import news_split_signal, reversal_signal

    idx = pd.bdate_range("2026-08-03", periods=80)
    rng = np.random.default_rng(3)
    spy = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.01, 80)), index=idx)
    stock = spy * np.cumprod(1 + rng.normal(0, 0.01, 80))
    stock.iloc[-1] = stock.iloc[-2] * (spy.iloc[-1] / spy.iloc[-2]) * 1.06  # +6% vs SPY on as_of
    as_of = idx[-1].date()
    rev = reversal_signal("XYZ", as_of, stock, spy)
    assert rev.source is Source.REVERSAL and rev.prob_up == 0.25  # big up move -> fade, capped
    win = (datetime(2026, 11, 19, 20, tzinfo=timezone.utc), datetime(2026, 11, 20, 21, 30, tzinfo=timezone.utc))
    quiet = news_split_signal("XYZ", as_of, stock, spy, [datetime(2026, 11, 18, tzinfo=timezone.utc)], win)
    assert quiet.prob_up == rev.prob_up and quiet.meta["has_news"] is False
    newsy = news_split_signal("XYZ", as_of, stock, spy, [datetime(2026, 11, 20, 14, tzinfo=timezone.utc)], win)
    assert newsy.prob_up == 0.75 and newsy.meta["n_news"] == 1  # same move with news -> follow
    # no bar after as_of may be used
    later = pd.concat([stock, pd.Series([1.0], index=[idx[-1] + pd.offsets.BDay()])])
    assert reversal_signal("XYZ", as_of, later, spy).prob_up == rev.prob_up


def test_run_daily_records_candidates(tmp_path):
    from datetime import datetime, timezone

    ohlcv = _ohlcv("uptrend")
    spy_o = _ohlcv("sideways")
    pick = lambda t: spy_o if t == "SPY" else ohlcv  # noqa: E731
    as_of = ohlcv["close"].index[-1].date()
    win = (datetime(2000, 1, 1, tzinfo=timezone.utc), datetime(2100, 1, 1, tzinfo=timezone.utc))
    led = Ledger()
    report = asyncio.run(
        run_daily(ledger=led, tickers=["AAPL"], as_of=as_of, get_ohlcv=pick,
                  get_prices=lambda t: _frame(ohlcv), run_council=None,
                  get_news=lambda t: [], news_window=win)
    )
    assert report.recorded["reversal"] == ["AAPL"] and report.recorded["news_split"] == ["AAPL"]
    no_news = asyncio.run(
        run_daily(ledger=Ledger(), tickers=["AAPL"], as_of=as_of, get_ohlcv=pick,
                  get_prices=lambda t: _frame(ohlcv), run_council=None)
    )
    assert no_news.recorded["reversal"] == ["AAPL"] and no_news.recorded["news_split"] == []


def test_slow_council_never_blocks_price_sources():
    ohlcv = _ohlcv("uptrend")
    as_of = ohlcv["close"].index[-1].date()

    async def stuck(ticker):
        await asyncio.sleep(10)

    led = Ledger()
    report = asyncio.run(
        run_daily(ledger=led, tickers=["AAPL", "MSFT"], council_tickers=["AAPL", "NVDA"], as_of=as_of,
                  get_ohlcv=lambda t: ohlcv, get_prices=lambda t: _frame(ohlcv), run_council=stuck,
                  council_timeout_s=0.05, council_budget_s=0.08)
    )
    assert report.recorded["quant"] == ["AAPL", "MSFT", "NVDA"]
    assert report.recorded["council"] == [] and report.failed["council"] == ["AAPL", "NVDA"]


def test_tradable_return_handles_duplicate_dates():
    from trading_sim.daily import tradable_return

    idx = pd.bdate_range("2026-11-02", periods=8)
    px = pd.DataFrame({"Open": np.arange(200.0, 208.0), "Close": np.arange(100.0, 108.0)}, index=idx)
    dup = pd.concat([px.iloc[:2], px])  # duplicate early bars (as yfinance occasionally emits)
    assert tradable_return(dup, date(2026, 11, 2), 5) == pytest.approx(105 / 201 - 1)


def test_run_daily_retry_backfills_missing_candidates_and_combined():
    from datetime import datetime, timezone

    ohlcv = _ohlcv("uptrend")
    spy_o = _ohlcv("sideways")
    pick = lambda t: spy_o if t == "SPY" else ohlcv  # noqa: E731
    as_of = ohlcv["close"].index[-1].date()
    win = (datetime(2000, 1, 1, tzinfo=timezone.utc), datetime(2100, 1, 1, tzinfo=timezone.utc))
    led = Ledger()
    led.record(Signal(ticker="AAPL", as_of=as_of, source=Source.QUANT, prob_up=0.4))
    led.record(Signal(ticker="AAPL", as_of=as_of, source=Source.COUNCIL, prob_up=0.6))

    async def boom(ticker):
        raise AssertionError("council must not re-run when already recorded")

    report = asyncio.run(
        run_daily(ledger=led, tickers=["AAPL"], as_of=as_of, get_ohlcv=pick,
                  get_prices=lambda t: _frame(ohlcv), run_council=boom,
                  get_news=lambda t: [], news_window=win)
    )
    assert report.recorded["quant"] == [] and report.recorded["council"] == []
    assert report.recorded["combined"] == ["AAPL"]
    assert report.recorded["reversal"] == ["AAPL"] and report.recorded["news_split"] == ["AAPL"]
    assert led.list_signals(source="combined").iloc[0]["prob_up"] == pytest.approx(0.5)



def test_later_run_combines_with_council_already_recorded():
    """3 Dec: the evening run recorded the council but quant failed; a later run with the council
    off (news no longer current) must still record combined from the council in the ledger."""
    ohlcv = _ohlcv("uptrend")
    as_of = ohlcv["close"].index[-1].date()
    led = Ledger()
    led.record(Signal(ticker="NVDA", as_of=as_of, source=Source.COUNCIL, prob_up=0.7))  # earlier run
    report = asyncio.run(
        run_daily(ledger=led, tickers=["NVDA"], as_of=as_of, get_ohlcv=lambda t: ohlcv,
                  get_prices=lambda t: _frame(ohlcv), run_council=None)
    )
    assert report.recorded["quant"] == ["NVDA"] and report.recorded["combined"] == ["NVDA"]
    assert report.recorded["council"] == []


def test_news_is_current_until_next_open():
    """The council and news_split may run until 09:30 New York time on the next weekday after
    as_of (returns are scored from that open), DST included, and are skipped after it."""
    from datetime import datetime, timezone

    from trading_sim.daily import news_is_current, next_open_after

    utc = timezone.utc
    thu = date(2026, 12, 3)  # winter: 09:30 ET = 14:30 UTC on Fri 4 Dec
    assert next_open_after(thu) == datetime(2026, 12, 4, 14, 30, tzinfo=utc)
    assert news_is_current(thu, datetime(2026, 12, 3, 21, 40, tzinfo=utc))  # usual run
    assert news_is_current(thu, datetime(2026, 12, 4, 0, 16, tzinfo=utc))  # past midnight UTC
    assert news_is_current(thu, datetime(2026, 12, 4, 14, 29, tzinfo=utc))  # just before the open
    assert not news_is_current(thu, datetime(2026, 12, 4, 14, 30, tzinfo=utc))  # market open
    assert not news_is_current(thu, datetime(2026, 12, 4, 20, 0, tzinfo=utc))

    fri = date(2026, 12, 4)  # next open is Monday
    assert news_is_current(fri, datetime(2026, 12, 7, 14, 0, tzinfo=utc))
    assert not news_is_current(fri, datetime(2026, 12, 7, 14, 31, tzinfo=utc))

    summer = date(2026, 7, 9)  # EDT: 09:30 ET = 13:30 UTC
    assert news_is_current(summer, datetime(2026, 7, 10, 13, 29, tzinfo=utc))
    assert not news_is_current(summer, datetime(2026, 7, 10, 13, 30, tzinfo=utc))

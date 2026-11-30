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
            get_closes=lambda t: ohlcv["close"],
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
                  get_closes=lambda t: ohlcv["close"], run_council=boom)
    )
    assert again.recorded["council"] == [] and again.scored == 0


def test_run_daily_without_council_records_quant_only(tmp_path):
    ohlcv = _ohlcv("sideways")
    led = Ledger()
    report = asyncio.run(
        run_daily(ledger=led, tickers=["AAPL"], as_of=ohlcv["close"].index[-1].date(),
                  get_ohlcv=lambda t: ohlcv, get_closes=lambda t: ohlcv["close"], run_council=None)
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
                  get_ohlcv=lambda t: ohlcv, get_closes=lambda t: ohlcv["close"],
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
                  get_closes=lambda t: ohlcv["close"], run_council=fake_council)
    )
    assert report.recorded["quant"] == [] and report.recorded["combined"] == ["NVDA"]
    comb = led.list_signals(source="combined").iloc[0]
    assert comb["meta"]["quant_prob"] == 0.3

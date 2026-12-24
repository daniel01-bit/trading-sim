"""Bug fixes 2026-12-23: no scoring across a missing session, no scoring on an unfinished bar."""

import sys
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trading_sim.daily import score_due, scoring_window, tradable_return
from trading_sim.ledger import Ledger
from trading_sim.sessions import final_bars, is_final, is_session, missing_sessions, session_close, sessions_after
from trading_sim.signals.schema import Signal, Source

UTC = timezone.utc


def _bars(days, seed=0):
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in days])
    c = pd.Series(100 + np.cumsum(np.random.default_rng(seed).normal(0, 1, len(idx))), index=idx)
    return pd.DataFrame({"Open": c - 0.3, "Close": c})


DEC = [f"2026-12-{d:02d}" for d in (1, 2, 3, 4, 7, 8, 9, 10, 11, 14, 15, 16, 17, 18, 21, 22, 23, 24, 28)]


def test_calendar_knows_holidays_and_the_christmas_eve_early_close():
    assert not is_session(date(2026, 12, 25)) and is_session(date(2026, 12, 24))
    assert session_close(date(2026, 12, 24)) == datetime(2026, 12, 24, 18, 0, tzinfo=UTC)  # 13:00 New York
    assert session_close(date(2026, 12, 23)) == datetime(2026, 12, 23, 21, 0, tzinfo=UTC)
    assert not is_final(date(2026, 12, 24), datetime(2026, 12, 24, 17, 59, tzinfo=UTC))
    assert is_final(date(2026, 12, 24), datetime(2026, 12, 24, 18, 20, tzinfo=UTC))
    assert [d.day for d in sessions_after(date(2026, 12, 22), 3)] == [22, 23, 24, 28]


def test_missing_bar_does_not_stretch_the_window():
    """As on 23 Dec: Yahoo dropped the 22 Dec bar. as_of 16 Dec + 5 sessions ends on 23 Dec;
    counting rows would end on 24 Dec instead and store a 6-session return for good."""
    full = _bars(DEC)
    gappy = full.drop(pd.Timestamp("2026-12-22"))
    late = datetime(2026, 12, 28, 23, 0, tzinfo=UTC)
    assert scoring_window(gappy, date(2026, 12, 16), 5, late) is None
    assert missing_sessions(gappy.index, date(2026, 12, 16), 5) == [date(2026, 12, 22)]
    w = scoring_window(full, date(2026, 12, 16), 5, late)
    assert list(w.index.day) == [16, 17, 18, 21, 22, 23]
    assert tradable_return(w, date(2026, 12, 16), 5) == pytest.approx(
        full.loc["2026-12-23", "Close"] / full.loc["2026-12-17", "Open"] - 1)


def test_unfinished_bar_is_not_used():
    """As on 15 Dec: a delayed cron at 15:42 UTC scored as_of 8 Dec on the intraday 15 Dec bar."""
    bars = _bars([d for d in DEC if d <= "2026-12-15"])
    intraday = datetime(2026, 12, 15, 15, 42, tzinfo=UTC)
    assert scoring_window(bars, date(2026, 12, 8), 5, intraday) is None
    assert pd.Timestamp("2026-12-15") not in final_bars(bars, intraday).index
    assert scoring_window(bars, date(2026, 12, 8), 5, datetime(2026, 12, 15, 21, 20, tzinfo=UTC)) is not None


def test_score_due_waits_for_the_missing_bar_then_scores(capsys):
    led = Ledger()
    led.record(Signal(ticker="AAPL", as_of=date(2026, 12, 16), source=Source.QUANT, prob_up=0.6))
    full = {"AAPL": _bars(DEC, 1), "SPY": _bars(DEC, 2)}
    gappy = {k: v.drop(pd.Timestamp("2026-12-22")) for k, v in full.items()}
    assert score_due(led, gappy.__getitem__, now=datetime(2026, 12, 24, 22, 0, tzinfo=UTC)) == 0
    assert "2026-12-22" in capsys.readouterr().out
    assert score_due(led, full.__getitem__, now=datetime(2026, 12, 24, 22, 0, tzinfo=UTC)) == 1
    oc = led.list_outcomes().iloc[0]
    want = full["AAPL"].loc["2026-12-23", "Close"] / full["AAPL"].loc["2026-12-17", "Open"] - 1
    assert oc["realized_return"] == pytest.approx(want)


def test_last_completed_session_uses_the_calendar():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    from daily_run import last_completed_session

    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in ("2026-12-22", "2026-12-23", "2026-12-24")])
    assert last_completed_session(idx, datetime(2026, 12, 24, 17, 0, tzinfo=UTC)) == date(2026, 12, 23)
    assert last_completed_session(idx, datetime(2026, 12, 24, 18, 30, tzinfo=UTC)) == date(2026, 12, 24)
    # a stray holiday row (25 Dec) is not a session
    idx2 = idx.append(pd.DatetimeIndex([pd.Timestamp("2026-12-25")]))
    assert last_completed_session(idx2, datetime(2026, 12, 26, 12, 0, tzinfo=UTC)) == date(2026, 12, 24)


def test_trade_result_waits_for_a_missing_session():
    from trading_sim.v2.daily import score_trades_due

    days = [d for d in pd.bdate_range("2026-11-02", "2026-12-23") if is_session(d)]
    c = pd.Series(np.linspace(100, 101, len(days)), index=pd.DatetimeIndex(days))
    h = pd.DataFrame({"open": c, "high": c + 0.2, "low": c - 0.2, "close": c})
    plan = {"action": "buy", "entry": float(c.iloc[0]), "atr": 5.0, "target_atr": 3.0, "stop_atr": 3.0,
            "max_hold_days": 10, "trail_atr": 9.0, "selected": True, "size_pct": 0.08}
    led = Ledger()
    led.record(Signal(ticker="X", as_of=days[0].date(), source=Source.QUANT_5D, prob_up=0.6, meta={"plan": plan}))
    now = datetime(2026, 12, 24, 22, 0, tzinfo=UTC)
    assert score_trades_due(led, {"X": h.drop(days[4])}, h, now=now) == 0  # time-stop exit, gap inside
    assert score_trades_due(led, {"X": h}, h, now=now) == 1


def test_rescore_unfinished_moves_only_intraday_outcomes_and_keeps_the_old_row():
    from trading_sim.daily import rescore_unfinished
    from trading_sim.evaluation.scoring import score

    led = Ledger()
    s1 = Signal(ticker="AAPL", as_of=date(2026, 12, 8), source=Source.QUANT, prob_up=0.6)   # exit 15 Dec
    s2 = Signal(ticker="AAPL", as_of=date(2026, 12, 9), source=Source.QUANT, prob_up=0.6)   # exit 16 Dec
    i1, i2 = led.record(s1), led.record(s2)
    led.record_outcome(i1, score(s1, 0.01, -0.0397))
    led.record_outcome(i2, score(s2, 0.02, 0.01))
    led.conn.execute("UPDATE outcomes SET scored_at = '2026-12-15 15:42:10' WHERE signal_id = ?", (i1,))
    led.conn.execute("UPDATE outcomes SET scored_at = '2026-12-16 22:06:00' WHERE signal_id = ?", (i2,))
    led.conn.commit()
    assert rescore_unfinished(led) == 1
    assert rescore_unfinished(led) == 0
    assert [sid for sid, _ in led.unscored()] == [i1]
    sup = led.list_superseded()
    assert list(sup["signal_id"]) == [i1] and sup.iloc[0]["old"]["spy_return"] == pytest.approx(-0.0397)
    full = {"AAPL": _bars(DEC, 1), "SPY": _bars(DEC, 2)}
    assert score_due(led, full.__getitem__, now=datetime(2026, 12, 24, 22, 0, tzinfo=UTC)) == 1
    assert len(led.list_outcomes()) == 2

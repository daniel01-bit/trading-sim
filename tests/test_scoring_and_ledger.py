from datetime import date

import pytest

from trading_sim.evaluation import score
from trading_sim.evaluation.scoring import ROUND_TRIP_COST
from trading_sim.ledger import Ledger
from trading_sim.signals import Signal, Source

D = date(2026, 12, 1)


def sig(p, source=Source.COUNCIL, ticker="NVDA", as_of=D):
    return Signal(ticker=ticker, as_of=as_of, source=source, prob_up=p)


def test_score_up_signal_that_was_right():
    o = score(sig(0.8), realized_return=0.03, spy_return=0.01)
    assert o.up and o.hit is True
    assert o.brier == pytest.approx(0.04)
    assert o.excess_return == pytest.approx(0.03 - ROUND_TRIP_COST - 0.01)


def test_score_down_signal_profits_from_fall():
    o = score(sig(0.2), realized_return=-0.02, spy_return=0.0)
    assert o.hit is True
    assert o.excess_return == pytest.approx(0.02 - ROUND_TRIP_COST)


def test_flat_signal_has_no_hit_and_no_excess():
    o = score(sig(0.5), realized_return=0.05, spy_return=0.01)
    assert o.hit is None and o.excess_return == 0.0
    assert o.brier == pytest.approx(0.25)


def test_ledger_first_write_wins():
    led = Ledger()
    a = led.record(sig(0.8))
    b = led.record(sig(0.1))  # same ticker/date/source: ignored
    assert a == b
    [(sid, stored)] = led.unscored()
    assert sid == a and stored.prob_up == 0.8


def test_ledger_stats_per_source():
    led = Ledger()
    s1 = led.record(sig(0.8))
    s2 = led.record(sig(0.3, ticker="AAPL"))
    led.record(sig(0.5, ticker="MSFT"))  # FLAT, stays unscored
    led.record(sig(0.6, source=Source.QUANT))
    led.record_outcome(s1, score(sig(0.8), 0.02, 0.0))
    led.record_outcome(s2, score(sig(0.3, ticker="AAPL"), 0.01, 0.0))

    st = led.stats(Source.COUNCIL)
    assert (st.n_signals, st.n_scored) == (3, 2)
    assert st.brier == pytest.approx((0.04 + 0.49) / 2)
    assert st.hit_rate == pytest.approx(0.5)
    assert len(led.unscored()) == 2  # MSFT council + NVDA quant
    assert led.stats(Source.QUANT).n_scored == 0


def test_dashboard_read_api_and_scoreboard():
    from trading_sim.evaluation import scoreboard

    led = Ledger()
    s1 = led.record(sig(0.8))
    led.record(sig(0.6, source=Source.QUANT))
    led.record_outcome(s1, score(sig(0.8), 0.02, 0.0))

    sigs = led.list_signals(source=Source.COUNCIL)
    assert list(sigs["ticker"]) == ["NVDA"] and sigs["as_of"].iloc[0] == D
    assert sigs["meta"].iloc[0] == {}
    assert len(led.list_signals(start=date(2026, 12, 2))) == 0

    outs = led.list_outcomes()
    assert list(outs["signal_id"]) == [s1]
    board = scoreboard(outs)
    row = board.set_index("source").loc["council"]
    assert row["n"] == 1 and row["hit_rate"] == 1.0
    assert scoreboard(outs.iloc[0:0]).empty


def test_scoreboard_ci_brackets_the_point_estimate():
    import numpy as np
    import pandas as pd
    from datetime import date, timedelta

    from trading_sim.evaluation import scoreboard_ci

    rng = np.random.default_rng(1)
    rows = []
    for d in range(40):
        for t in range(5):
            hit = bool(rng.random() < 0.6)
            rows.append({"source": "quant", "as_of": date(2026, 1, 1) + timedelta(days=d), "direction": "up",
                         "brier": 0.2 + 0.1 * rng.random(), "hit": hit, "excess_return": rng.normal(0, 0.02),
                         "brier_vs_spy": 0.25, "hit_vs_spy": hit})
    sb = scoreboard_ci(pd.DataFrame(rows), n_boot=300)
    r = sb.iloc[0]
    assert r["n"] == 200 and r["n_dates"] == 40
    for m in ["brier", "hit_rate", "mean_excess", "hit_vs_spy"]:
        assert r[f"{m}_lo"] <= r[m] <= r[f"{m}_hi"]
    assert r["hit_rate_hi"] - r["hit_rate_lo"] > 0.05  # 200 correlated rows are not 200 coin flips
    again = scoreboard_ci(pd.DataFrame(rows), n_boot=300)
    assert again.equals(sb)  # deterministic


# ---- bug fix 2026-12-13: a short is benchmarked against short SPY -----------------------------

import sqlite3  # noqa: E402

from trading_sim.evaluation.scoring import ROUND_TRIP_COST  # noqa: E402


def _s(prob):
    return Signal(ticker="AAPL", as_of=date(2026, 12, 1), source=Source.QUANT, prob_up=prob)


@pytest.mark.parametrize("prob", [0.7, 0.3])
@pytest.mark.parametrize("move", [-0.04, 0.04])
def test_stock_equal_to_spy_gives_minus_cost_both_directions(prob, move):
    o = score(_s(prob), move, move)
    assert o.excess_return == pytest.approx(-ROUND_TRIP_COST)


def test_short_in_falling_market_is_not_credited_twice():
    o = score(_s(0.3), -0.02, -0.05)  # stock fell 2%, SPY fell 5%: the short lagged short SPY
    assert o.excess_return == pytest.approx(0.02 - ROUND_TRIP_COST - 0.05)
    assert o.excess_return_v1 == pytest.approx(0.02 - ROUND_TRIP_COST + 0.05)  # the old, buggy value


def test_old_ledger_is_rescored_once(tmp_path):
    path = tmp_path / "old.db"
    led = Ledger(path)
    up = led.record(_s(0.7))
    down = led.record(Signal(ticker="MSFT", as_of=date(2026, 12, 1), source=Source.QUANT, prob_up=0.3))
    led.record_outcome(up, score(_s(0.7), 0.01, -0.03))
    led.record_outcome(down, score(Signal(ticker="MSFT", as_of=date(2026, 12, 1), source=Source.QUANT, prob_up=0.3), -0.02, -0.05))
    led.close()
    # simulate a ledger written before the fix: old formula, no excess_return_v1 column
    c = sqlite3.connect(path)
    c.execute("UPDATE outcomes SET excess_return = excess_return_v1")
    c.execute("ALTER TABLE outcomes DROP COLUMN excess_return_v1")
    c.commit()
    c.close()
    for _ in range(2):  # opening twice must not re-apply the fix
        led = Ledger(path)
        o = led.list_outcomes().set_index("ticker")
        led.close()
    assert o.loc["AAPL", "excess_return"] == pytest.approx(0.01 - ROUND_TRIP_COST + 0.03)
    assert o.loc["AAPL", "excess_return_v1"] == pytest.approx(o.loc["AAPL", "excess_return"])
    assert o.loc["MSFT", "excess_return"] == pytest.approx(0.02 - ROUND_TRIP_COST - 0.05)
    assert o.loc["MSFT", "excess_return_v1"] == pytest.approx(0.02 - ROUND_TRIP_COST + 0.05)

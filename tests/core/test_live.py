"""The forward record: append-only targets, paper equity, the history guard and late price data."""

from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from trading_sim.core import engine as E
from trading_sim.core import live as L
from trading_sim.core import rules as R
from trading_sim.v2 import collect

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import check_store  # noqa: E402

STOCKS = [f"S{i:02d}" for i in range(24)]


@pytest.fixture(scope="module")
def market():
    idx = pd.bdate_range("2015-01-01", "2017-12-29")
    rng = np.random.default_rng(5)
    cols = [*R.ETFS, *STOCKS]
    closes = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0.0004, 0.01, (len(idx), len(cols))), axis=0)), index=idx, columns=cols)
    return closes, pd.Series(0.00005, index=idx)


def daily_run(store, closes, cash, day):
    px = closes.loc[:day]
    return L.run(store, px[list(R.ETFS)], px[STOCKS], cash.loc[:day], px.index[-1].date(), {})


def test_live_record_matches_the_backtest_engine(market):
    closes, cash = market
    store = L.CoreStore()
    days = closes.loc["2017-06-20":"2017-09-15"].index
    for d in days:
        lines = daily_run(store, closes, cash, d)
        assert not [x for x in lines if x.startswith("!")], lines
    nav = store.nav()
    assert set(nav.columns) == {*R.RULES, *L.BENCHMARKS}
    # from the first shared decision on, live and backtest hold the same thing
    bt = E.simulate(R.targets("sector_mom", closes, cash), closes, cash).returns
    lv = nav["sector_mom"].pct_change()
    np.testing.assert_allclose(lv.loc["2017-07-05":], bt.loc["2017-07-05":days[-1]], atol=1e-12)
    spy = closes["SPY"].loc[days[1]:days[-1]]
    assert nav["spy_hold"].iloc[-1] == pytest.approx(0.997 * spy.iloc[-1] / spy.iloc[0])


def test_first_write_wins_and_missing_prices_record_nothing(market):
    closes, cash = market
    store = L.CoreStore()
    d = date(2017, 6, 20)
    assert store.record("core_vol", d, d, {"SPY": 0.5}) and not store.record("core_vol", d, d, {"SPY": 0.9})
    assert store.targets("core_vol")["weights"].iloc[0] == {"SPY": 0.5}
    lines = L.run(store, None, closes.loc[:"2017-06-21", STOCKS], cash, date(2017, 6, 21), {})
    assert any(x.startswith("! core_vol") for x in lines)
    assert len(store.targets("core_vol")) == 1 and len(store.targets("stock_mom")) == 1


def test_all_cash_plan_can_be_marked(market):
    closes, cash = market
    store = L.CoreStore()
    store.record("core_dual", date(2017, 6, 20), date(2017, 5, 31), {})
    assert L.mark(store, "core_dual", closes, cash) > 100
    assert store.nav()["core_dual"].iloc[-1] > 1.0


def test_history_guard(tmp_path):
    store = L.CoreStore(tmp_path / "x.db")
    store.close()
    (tmp_path / "data").mkdir()
    p = tmp_path / "data" / "core.db"
    s = L.CoreStore(p)
    s.record("a", date(2026, 1, 1), date(2026, 1, 1), {"SPY": 1})
    s.record("a", date(2026, 1, 2), date(2026, 1, 1), {"SPY": 1})
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "data"], check=True)
    subprocess.run([*git, "commit", "-qm", "x"], check=True)
    s.record("a", date(2026, 1, 5), date(2026, 1, 1), {"SPY": 1})
    assert check_store.main(str(tmp_path)) == 0
    s.conn.execute("DELETE FROM targets WHERE as_of < '2026-01-05'")
    s.conn.commit()
    assert check_store.main(str(tmp_path)) == 1
    s.close()
    p.write_bytes(b"not a database")
    assert check_store.main(str(tmp_path)) == 1


def test_late_bar_is_retried(monkeypatch):
    idx = pd.to_datetime(["2026-12-16", "2026-12-17"])
    late = pd.DataFrame({"close": [1.0, np.nan]}, index=idx)
    good = pd.DataFrame({"close": [1.0, 2.0]}, index=idx)
    seen = iter([late, good])
    monkeypatch.setattr(collect, "_fetch_once", lambda t, s: next(seen))
    assert collect.fetch_history("X", want=date(2026, 12, 17), wait=0)["close"].iloc[-1] == 2.0
    monkeypatch.setattr(collect, "_fetch_once", lambda t, s: late)
    assert len(collect.fetch_history("X", want=date(2026, 12, 17), wait=0)) == 2  # still late: returned as it is

    def boom(t, s):
        raise ValueError("down")

    monkeypatch.setattr(collect, "_fetch_once", boom)
    with pytest.raises(ValueError):
        collect.fetch_history("X", wait=0)


def test_split_after_the_plan_does_not_change_the_trade():
    """The same trade scored before and after a 10:1 split gives the same result."""
    from trading_sim.ledger import Ledger
    from trading_sim.signals.schema import Signal, Source
    from trading_sim.v2.daily import score_trades_due

    idx = pd.bdate_range("2026-01-05", periods=15)
    c = pd.Series(np.linspace(100, 110, 15), index=idx)
    h = pd.DataFrame({"open": c, "high": c + 0.5, "low": c - 0.5, "close": c})
    plan = {"action": "buy", "entry": 100.0, "atr": 2.0, "target_atr": 2.0, "stop_atr": 1.5, "max_hold_days": 10,
            "trail_atr": 1.5, "selected": True, "size_pct": 0.08}
    res = []
    for k in (1.0, 0.1):
        led = Ledger()
        led.record(Signal(ticker="X", as_of=idx[0].date(), source=Source.QUANT_5D, prob_up=0.6, meta={"plan": plan}))
        assert score_trades_due(led, {"X": h * k}, h) == 1
        res.append(led.list_trade_results().iloc[0])
    assert res[0]["exit_reason"] == res[1]["exit_reason"] == "target"
    assert res[0]["ret"] == pytest.approx(res[1]["ret"]) and bool(res[0]["selected"]) and res[0]["size_pct"] == 0.08

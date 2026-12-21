"""v3 core rules and engine, on made-up prices."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from trading_sim.core import engine as E
from trading_sim.core import rules as R
from trading_sim.core.data import parse_french_daily

STOCKS = [f"S{i:02d}" for i in range(24)]
SECTOR = {s: f"G{i % 6}" for i, s in enumerate(STOCKS)}


@pytest.fixture(scope="module")
def market():
    idx = pd.bdate_range("2015-01-01", "2018-12-31")
    rng = np.random.default_rng(3)
    cols = [*R.ETFS, *STOCKS]
    r = rng.normal(0.0004, 0.011, (len(idx), len(cols))) + rng.normal(0, 0.006, (len(idx), 1))
    closes = pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=idx, columns=cols)
    return closes, pd.Series(0.00008, index=idx)


def universe(name, closes):
    return closes[STOCKS] if name in R.STOCK_RULES else closes


@pytest.mark.parametrize("name", R.RULES)
def test_no_look_ahead(market, name):
    """Cutting the data at any date never changes a decision made by then."""
    closes, cash = market
    full = R.targets(name, universe(name, closes), cash, SECTOR)
    for cut in ("2017-03-15", "2017-08-31", "2018-02-07"):
        part = R.targets(name, universe(name, closes.loc[:cut]), cash.loc[:cut], SECTOR)
        assert len(part) > 3
        pd.testing.assert_frame_equal(part, full.loc[part.index], check_freq=False)
        assert part.index.equals(full.loc[:cut].index)


@pytest.mark.parametrize("name", R.RULES)
def test_weights_are_long_only_and_unlevered(market, name):
    closes, cash = market
    w = R.targets(name, universe(name, closes), cash, SECTOR)
    assert (w >= 0).all().all() and (w.sum(axis=1) <= 1 + 1e-9).all()
    res = E.simulate(w, closes, cash)
    assert (res.weights.sum(axis=1) <= 1 + 1e-9).all() and res.returns.notna().all()


def test_trade_happens_one_session_after_the_decision():
    idx = pd.bdate_range("2020-01-01", periods=5)
    closes = pd.DataFrame({"A": [100.0, 110.0, 121.0, 133.1, 146.41]}, index=idx)
    res = E.simulate(pd.DataFrame({"A": [1.0]}, index=idx[:1]), closes, pd.Series(0.0, index=idx), cost=0.01)
    assert res.returns.index[0] == idx[1]
    np.testing.assert_allclose(res.returns.to_numpy(), [-0.01, 0.1, 0.1, 0.1])


def test_cost_drift_and_cash_interest():
    idx = pd.bdate_range("2020-01-01", periods=4)
    closes = pd.DataFrame({"A": [100.0, 100.0, 200.0, 200.0]}, index=idx)
    res = E.simulate(pd.DataFrame({"A": [0.5, 0.5]}, index=[idx[0], idx[2]]), closes, pd.Series(0.01, index=idx), cost=0.0)
    np.testing.assert_allclose(res.returns.to_numpy(), [0.0, 0.505, (1.01 * 0.505 / 1.505 + 1.0 / 1.505) - 1])
    assert res.turnover.iloc[-1] > 0.1  # the winner had drifted above half and was cut back


def test_leverage_is_refused():
    idx = pd.bdate_range("2020-01-01", periods=3)
    closes = pd.DataFrame({"A": [1.0, 1, 1]}, index=idx)
    with pytest.raises(ValueError):
        E.simulate(pd.DataFrame({"A": [1.2]}, index=idx[:1]), closes, pd.Series(0.0, index=idx))


def test_month_ends_skip_an_unfinished_month():
    assert R.month_ends(pd.bdate_range("2026-10-01", "2026-12-18"))[-1] == pd.Timestamp("2026-11-30")
    assert R.month_ends(pd.bdate_range("2026-10-01", "2026-12-31"))[-1] == pd.Timestamp("2026-12-31")


def test_buffer_and_group_cap():
    assert R.hold_with_buffer(list("abcdef"), ["d", "f"], 3, 5) == ["d", "a", "b"]
    assert R.hold_with_buffer(list("abcd"), [], 3, 4, {"a": "x", "b": "x", "c": "x", "d": "y"}, 2) == ["a", "b", "d"]


def test_sharpe_test_finds_a_real_difference_and_not_a_fake_one():
    idx = pd.bdate_range("2000-01-03", periods=3000)
    rng = np.random.default_rng(1)
    b = pd.Series(rng.normal(0.0003, 0.01, 3000), index=idx)
    cash = pd.Series(0.0, index=idx)
    assert E.sharpe_diff_test(b + 0.0008 + rng.normal(0, 0.001, 3000), b, cash)["p"] < 0.01
    same = E.sharpe_diff_test(b + rng.normal(0, 0.0005, 3000), b, cash)
    assert same["p"] > 0.05 and same["lo"] < 0 < same["hi"]
    assert E.cagr_at_vol(b * 0.5, b, cash) == pytest.approx(E.stats(b, cash)["cagr"], abs=1e-9)


def test_parse_french():
    txt = "note\n\n,Mkt-RF,RF\n19260701,    0.10,   0.009\n19260702,  -99.99,   0.009\n\nEqual\n19260701,9,9\n"
    df = parse_french_daily(txt)
    assert len(df) == 2 and df.iloc[0, 0] == pytest.approx(0.001) and np.isnan(df.iloc[1, 0])

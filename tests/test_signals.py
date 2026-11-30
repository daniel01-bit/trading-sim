from datetime import date

import pytest
from pydantic import ValidationError

from trading_sim.signals import Direction, Signal, Source, combine

D = date(2026, 12, 1)


def sig(source=Source.COUNCIL, p=0.7, **kw):
    return Signal(ticker=kw.pop("ticker", "nvda"), as_of=kw.pop("as_of", D), source=source, prob_up=p, **kw)


def test_ticker_is_normalised_and_direction_derived():
    s = sig(p=0.7)
    assert s.ticker == "NVDA"
    assert s.direction is Direction.UP
    assert sig(p=0.3).direction is Direction.DOWN
    assert sig(p=0.52).direction is Direction.FLAT


def test_prob_out_of_range_is_rejected():
    with pytest.raises(ValidationError):
        sig(p=1.2)


def test_signal_is_immutable():
    with pytest.raises(ValidationError):
        sig().prob_up = 0.1


def test_combine_is_fixed_weight_average():
    c = combine(sig(Source.COUNCIL, 0.8), sig(Source.QUANT, 0.4))
    assert c.source is Source.COMBINED
    assert c.prob_up == pytest.approx(0.6)
    assert c.meta["council_weight"] == 0.5


def test_combine_rejects_mismatched_signals():
    with pytest.raises(ValueError):
        combine(sig(Source.COUNCIL), sig(Source.QUANT, ticker="AAPL"))
    with pytest.raises(ValueError):
        combine(sig(Source.COUNCIL), sig(Source.QUANT, as_of=date(2026, 12, 2)))

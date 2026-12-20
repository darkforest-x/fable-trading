import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_open_gap as audit


@pytest.mark.parametrize("side,opening", [(1, 100.05), (-1, 99.95)])
def test_exact_five_bp_is_not_beyond_the_allowance(side, opening):
    result = audit.gap(side, 100., opening, opening, opening)
    assert result["open_bps"] == 5.
    assert not result["outside"] and not result["entire_bar"]


@pytest.mark.parametrize("side,opening,low,high", [(1, 101., 100., 101.), (-1, 99., 99., 100.)])
def test_price_can_return_to_the_quote_without_demonstrating_an_available_fill(side, opening, low, high):
    result = audit.gap(side, 100., opening, low, high)
    assert result["outside"] and not result["entire_bar"]
    assert audit.gap(side, 100., opening, opening, opening)["entire_bar"]
    assert not audit.gap(-side, 100., opening, low, high)["outside"]


def test_only_the_next_open_is_compared_with_the_delayed_close():
    bars = {"a": (2, np.array([[90., 89., 101., 100.], [101., 100.5, 110., 109.]]))}
    times = np.arange(4)*audit.m.o.FIVE
    t = dict(symbol="a", model="M1-C", side=1, price=100., time=times[2], i=2)
    r = audit.observed(t, bars, times)
    assert r["quote"] == 100. and r["open_bps"] == 100. and r["entire_bar"]
    with pytest.raises(AssertionError):
        audit.observed(dict(t, i=3, time=times[3]), bars, times)
    with pytest.raises(AssertionError):
        audit.observed(dict(t, price=90.), bars, times)
    with pytest.raises(ValueError):
        audit.gap(1, 100., float("nan"), 100., 105.)


def test_notional_uses_original_units_not_equal_weights():
    data = {"a": dict(i=1, quote=10., outside=True), "b": dict(i=2, quote=30., outside=False)}
    orders = [dict(event="a", i=1, units=9.), dict(event="b", i=2, units=1.)]
    assert audit.weight(data, orders)["fraction"] == .75
    with pytest.raises(AssertionError):
        audit.weight(data, orders*2)

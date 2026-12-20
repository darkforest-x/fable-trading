import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_maker_touch as study


@pytest.mark.parametrize("side,limit,fill,expected", [
    (1, 101., 101., "touch"), (1, 100.9999999, 101., "through"), (1, 101.0000001, 101., "miss"),
    (-1, 99., 99., "touch"), (-1, 99.0000001, 99., "through"), (-1, 98.9999999, 99., "miss")])
def test_strict_side_specific_crossing_compares_limit_not_fill(side, limit, fill, expected):
    label = study.classify(side, limit, fill, 100., 99., 101.)
    assert label["classification"] == expected and label["fill_inside"]
    assert label["worse"] == (expected == "miss")


def test_gap_can_cross_limit_while_target_price_is_outside_bar():
    outcome = study.classify(1, 100., 100., 102., 101., 103.)
    assert outcome["opening_through"] and outcome["classification"] == "through"
    assert outcome["fill_at_limit"] and not outcome["fill_inside"]
    with pytest.raises(ValueError):
        study.classify(-1, 101., 100., 90., 99., 102.)


def test_join_native_exit_leg_to_its_own_bar_and_count_entry_once():
    grid = np.arange(5)*study.m.o.FIVE
    prices = np.array([[101., 99., 120., 100.], [101., 99., 110., 105.],
                       [106., 99., 112., 108.], [101., 99., 122., 110.]])
    legs = [dict(key="s/1", reason=4, j=3, exit_time=int(grid[3]), exit_price=111., gross=1.1,
                 fees=.00722, friction=.005, funding=0., net=1.08778),
            dict(key="s/0", reason=4, j=2, exit_time=int(grid[2]), exit_price=110., gross=1.,
                 fees=.0072, friction=.005, funding=0., net=.9878)]
    t = dict(i=1, time=int(grid[1]), symbol="s", side=1, price=100., risk=10., targets=[110., 111.],
             legs=legs, net_r=1.03779)
    r = study.inspect(t, {"s": (1, prices)}, grid)
    assert [u["classification"] for u in r["legs"]] == ["touch", "through"]
    account = dict(insolvent=False, trades=1, orders=[dict(event="a", i=1, units=2., risk=20., net=20.7558)],
                   turnover=200., components=dict(gross=21., fees=.1442, friction=.10, funding=0., net=20.7558))
    result = study.exposure(account, {"a": t}, {"a": r})
    assert result["entry"] == 200. and result["exits"] == result["maker_amount"] == 221.
    assert result["groups"]["touch"] == dict(n=1, parents=1, first=1, amount=110.)
    legs[0]["fees"] = .005
    with pytest.raises(AssertionError):
        study.inspect(t, {"s": (1, prices)}, grid)

import pytest

from yoyo.research_workspace.spike_goal import mac_v6_volume_floor as study


def test_following_bar_and_same_bar_half_exits_require_gross_size():
    record = dict(symbol="A", entry=10., i=3, legs=[dict(j=4, part=0, fill=11.), dict(j=4, part=1, fill=12.)])
    groups = study.group_orders([dict(event="x", units=8., i=3)], {"x": record})
    assert list(groups) == [("A", 4)]
    r = study.requirements(groups["A", 4], 32.)
    assert r["minimum"] == .5 and r["entry"] and r["exit"]
    assert r["quantity"] == 16. and r["notional"] == 172.


def test_do_not_sum_different_instruments_or_multiply_across_distinct_bars():
    orders = [dict(event=k, units=6., i=4) for k in "ab"]
    records = {k: dict(symbol=k, entry=5., i=4,
                       legs=[dict(j=5, part=0, fill=4.), dict(j=8, part=1, fill=3.)]) for k in "ab"}
    groups = study.group_orders(orders, records)
    assert len(groups) == 4
    assert study.requirements(groups["a", 5], 3.)["minimum"] == 3.
    assert study.requirements(groups["b", 8], 3.)["minimum"] == 1.


def test_zero_is_missing_capacity_and_bad_inputs_cannot_be_used():
    part = ("z", -1, 5., 6.)
    assert study.requirements([part], 0.)["minimum"] is None
    for v in [-1., float("nan"), float("inf")]:
        with pytest.raises(ValueError):
            study.requirements([part], v)
    with pytest.raises(AssertionError):
        study.requirements([part, part], 2.)
    with pytest.raises(ValueError):
        study.requirements([("z", 1, 0, 6.)], 2.)

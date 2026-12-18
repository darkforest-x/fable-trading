import pytest

from yoyo.research_workspace.spike_goal import chart_quarter as x


def test_only_closed_decisions_can_enter_the_preset():
    tick = x.o.QUARTER
    t = dict(t=5*tick,origin=tick,arm="V3",model="M1-A",msb=3*tick,plan_time=4*tick,
             close=20.,reference=20.)
    x.check(t)
    for mutation in (dict(t=5*tick-1),dict(msb=6*tick),dict(plan_time=5*tick),dict(reference=20.01)):
        with pytest.raises(AssertionError):
            x.check(dict(t,**mutation))


def test_identity_ignores_the_probe_namespace_but_keeps_price_and_clock():
    t = dict(t=100,symbol="XYZ",close=10.,entry=11.,event="V4.2/xyz",arm="V4.2")
    alias = dict(t,arm="reclaim",event="reclaim/xyz",line=8)
    assert x.comparable(t) == x.comparable(alias)
    for change in (dict(t=110),dict(close=11.),dict(entry=9.)):
        assert x.comparable(t) != x.comparable(dict(alias,**change))

import pytest

from yoyo.research_workspace.spike_goal import mac_two_pool as m


def test_early_and_full_close_are_ordered_before_deduplication():
    h = m.radar.HOUR
    r = dict(arm="V4.2",event="e",model="M1-C",t=11*h,msb=10*h,origin=6*h,close=4,
             reference=4,plan_time=11*h-m.o.QUARTER)
    data = dict(early=[r],rows=[dict(r,t=12*h)])
    b = dict(start=0,monday=True)
    assert [v["t"] for v in m.join(data,b,12*h)]==[11*h,12*h]
    with pytest.raises(AssertionError):
        m.join(data,b,11*h)
    with pytest.raises(AssertionError):
        m.join(dict(data,early=[dict(r,arm="V3")]),b,12*h)
    with pytest.raises(AssertionError):
        m.join(dict(data,early=[r,r]),b,12*h)

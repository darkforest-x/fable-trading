import pytest

from yoyo.research_workspace.spike_goal import mac_lower_half as m


def test_lower_edge_inclusive_and_midpoint_exclusive():
    box = dict(ready=0,crossing=m.o.QUARTER,decision=m.o.QUARTER+m.o.FIVE,
               bottom=100.,upper=120.,mid=110.,keep=False)
    assert m.inside(dict(box,close=100.))
    assert not m.inside(dict(box,close=99.99))
    assert not m.inside(dict(box,close=110.,keep=True))
    with pytest.raises(AssertionError):
        m.inside(dict(box,close=108.,decision=m.o.QUARTER))
    with pytest.raises(AssertionError):
        m.inside(dict(box,close=108.,keep=True))


def test_native_m2a_only_and_no_quote_in_decision():
    t = dict(draw=0,model="M2-A",side=1,event="Weekly/V3/X")
    assert m.source.clocks.weekly(t)
    for key,v in (("draw",1),("model","M1-C"),("event","Weekly/V4.2/X"),("side",-1)):
        assert not m.source.clocks.weekly(dict(t,**{key:v}))

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_unused_mid as m


@pytest.mark.parametrize("side",[1,-1])
def test_msb_and_later_quote_are_outside_the_decision(side):
    times = np.arange(4)*m.o.FIVE
    r = dict(origin=-m.o.FIVE,msb=0,t=2*m.o.FIVE,side=side,mid=10,close=10-side)
    path = np.array([10,10-side,10-side,10])
    assert m.observed(r,times,path,path,path)["first"] is None
    extreme = path.copy()
    extreme[2] = 10
    assert m.observed(r,times,extreme,extreme,path)["first"]==r["t"]
    extreme[1] = 10
    assert m.observed(r,times,extreme,extreme,path)["first"]==m.o.FIVE


def test_internal_gap_fails_closed():
    r = dict(origin=-m.o.FIVE,msb=0,t=2*m.o.FIVE,side=1,mid=10,close=9)
    quotes = np.array([9,9])
    with pytest.raises(AssertionError):
        m.observed(r,np.array([0,r["t"]]),quotes,quotes,quotes)

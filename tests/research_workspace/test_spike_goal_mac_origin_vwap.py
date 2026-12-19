import sys

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_origin_vwap as x


def sample():
    return np.array([[0,30,30,30,100],[x.o.FIVE,12,8,10,3],[2*x.o.FIVE,14,12,13,1],
                     [3*x.o.FIVE,5,1,3,900]],dtype=float)


def test_signal_close_included_but_not_the_execution_quote():
    data = sample()
    row = dict(origin=x.o.FIVE,t=3*x.o.FIVE,side=1,close=13)
    q = x.request(row,data)
    proof = x.measure(q,data)
    assert proof["average"]==10.75 and proof["keep"] and proof["bars"]==2
    data[3,1:] = 1000
    assert proof==x.measure(q,data)==x.measure(q,data[:3])
    assert not x.measure(dict(q,side=-1),data)["keep"]
    with pytest.raises(AssertionError):
        x.request(dict(row,origin=1),data)


def test_no_signal_on_zero_volume_or_constant_price():
    data = sample()
    q = dict(begin=0,end=1,side=1)
    assert not x.measure(q,data)["keep"]
    data[:,4] = 0.
    out = x.measure(dict(q,end=4),data)
    assert not out["keep"] and out["average"] is None


@pytest.mark.skipif(sys.platform!="darwin",reason="Native Mac check")
def test_swift_matches_both_directions_and_clipped_prefix(tmp_path):
    data = sample()
    exe = x.build(tmp_path)
    qs = {s:dict(begin=1,end=3,side=s) for s in (-1,1)}
    proof = {k:x.measure(q,data) for k,q in qs.items()}
    x.check(exe,data,qs,proof)
    x.check(exe,data[:3],qs,proof)

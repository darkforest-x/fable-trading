import pytest

from yoyo.research_workspace.spike_goal import mac_half_follow as m


def test_native_origin_uses_both_halves_and_no_future_bar():
    q = m.o.QUARTER
    bars = [dict(t=j*q,end=(j+1)*q,l=lo,h=hi) for j,(lo,hi) in enumerate([(9,10),(7,14),(3,20)])]
    row = dict(t=4*q,origin=2*q,side=1)
    assert m.origin(row,2*q,bars,2*q)==7
    assert m.origin(dict(row,side=-1),2*q,bars,2*q)==14
    for bad in (dict(row,t=3*q),dict(row,origin=3*q),dict(row,origin=4*q)):
        with pytest.raises(AssertionError):
            m.origin(bad,2*q,bars,2*q)
    with pytest.raises(AssertionError):
        m.origin(row,2*q,bars[::2],2*q)


def test_archived_schedule_unchanged():
    prior = m.cloud.schedule.__globals__["x"]
    private = m.scoped(m.cloud.schedule,x=m.chain)
    assert private.__globals__["x"] is m.chain
    assert m.cloud.schedule.__globals__["x"] is prior
    assert "winter" not in prior.WINDOWS and "winter" in m.chain.WINDOWS

import pytest

from yoyo.research_workspace.spike_goal import mac_upper_cross_capital as u


def test_same_week_upper_wick_strictly_before_confirmation():
    q = u.o.QUARTER
    row = dict(t=4*q,entry_time=4*q+u.o.FIVE,week="w",symbol="BTC",arm="V3",model="M1-D",side=-1)
    wick = dict(previous=10,line=10,high=11,ready=q,t=3*q,week="w",symbol="BTC",event="ok")
    wrong = [dict(wick,t=4*q),dict(wick,t=5*q),dict(wick,symbol="ETH"),dict(wick,week="old")]
    assert u.lookup(row,wrong) is None
    assert u.lookup(row,wrong+[wick,dict(wick,t=2*q,event="earlier")])=="ok"
    with pytest.raises(AssertionError):
        u.lookup(row,[dict(wick,ready=3*q)])
    with pytest.raises(AssertionError):
        u.lookup(dict(row,side=1),[wick])

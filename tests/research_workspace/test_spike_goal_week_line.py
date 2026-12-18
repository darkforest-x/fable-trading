import pytest

from yoyo.research_workspace.spike_goal import week_line as w


def test_strict_extension_is_distinct_from_range_and_next_quote():
    box = dict(high=110.,low=100.,mid=105.,ready=900)
    row = dict(model="M1-C",side=1,swept=True,t=1200,mid=105.,target=110.,entry=120.)
    line = 100.-.618*10
    for price,ok in ((line-1,False),(line,False),(line+.01,True)):
        r = dict(row,close=price)
        check = w.inside.decide(r,box)
        assert not check["inside"] and w.held(r,check)==ok
        with pytest.raises(AssertionError):
            w.held(dict(r,t=2400),check)

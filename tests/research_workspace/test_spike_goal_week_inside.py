import pytest

from yoyo.research_workspace.spike_goal import week_inside as w


def test_no_pairs_is_not_zero_mean_excess():
    groups = dict(matched=[],random1=[],random2=[])
    assert w.study.paired_sample(groups) is None
    with pytest.raises(AssertionError):
        w.study.paired_sample(dict(groups,random2=[{}]))


def test_known_close_only():
    box = dict(high=12.,low=8.,mid=10.,ready=1000)
    row = dict(swept=True,t=1000,side=1,model="M1-C",mid=10.,target=12.,close=8.,entry=9.)
    assert not w.decide(row,box)["inside"]
    assert w.decide(dict(row,close=8.1,entry=7.),box)["inside"]
    for bad in (dict(t=999),dict(mid=9.),dict(target=13.)):
        with pytest.raises(AssertionError):
            w.decide(dict(row,**bad),box)


def test_one_complete_monday():
    rows = [(300+j*w.o.FIVE,1,2+j,1) for j in range(288)]
    assert w.monday(rows,300)["high"]==289
    for bad in (rows[1:],rows+[rows[-1]],rows[1:]+rows[:1]):
        with pytest.raises(AssertionError):
            w.monday(bad,300)

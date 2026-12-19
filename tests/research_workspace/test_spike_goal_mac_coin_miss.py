import pytest

from yoyo.research_workspace.spike_goal import mac_coin_miss as m


def test_change_one_fixed_reference_without_mutating_the_original():
    closed = dict(preceding=(10,dict(A=-5.,B=-3.)),primary=(20,dict(X=-1.)))
    changed = m.schedule(closed,"preceding",dict(A=-1.,B=-3.))
    assert m.prior.pick(12,closed)["symbol"]=="A"
    assert m.prior.pick(12,changed)["symbol"]=="B"
    assert m.prior.pick(21,closed)==m.prior.pick(21,changed)
    assert m.lowest({"B":1.,"A":1.})=="A"
    with pytest.raises(AssertionError):
        m.schedule(closed,"recent",dict(X=1.))


def test_count_reference_misses_not_distinct_successor_outcomes():
    group = m.summarize({"A":["1","2"],"B":["3","4","5"]},"A")
    assert group["count"]==5 and group["changed"]==3 and group["frequency"]["A"]==2

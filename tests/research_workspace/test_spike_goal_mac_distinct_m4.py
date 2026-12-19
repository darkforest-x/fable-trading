import pytest

from yoyo.research_workspace.spike_goal import mac_distinct_m4 as m


def test_only_both_sets_of_minima_support_an_independent_smt():
    row = dict(first=[0,3600],second=[7200],signal=10800,smt=True,shared=False)
    assert m.distinct(row)
    assert not m.distinct(dict(row,second=[3600,7200],shared=True))
    assert not m.distinct(dict(row,smt=False))
    assert m.distinct(dict(row,net_r=-1))==m.distinct(dict(row,net_r=50))
    for change in (dict(signal=10799),dict(first=[]),dict(second=[3600])):
        with pytest.raises(AssertionError):
            m.distinct(dict(row,**change))

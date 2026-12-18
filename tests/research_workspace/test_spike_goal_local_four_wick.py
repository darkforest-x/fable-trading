import pytest

from yoyo.research_workspace.spike_goal import local_four_wick as w


def account(**values):
    return dict(accepted=[dict(event=k,net=v) for k,v in values.items()],end=1000+sum(values.values()))


def test_repriced_same_id_is_not_a_resize():
    a = account(old=3,lost=5,common=7,replaced=-2)
    b = account(common=8,replaced=4,new=-1,freed=2)
    change = dict(removed=["old","replaced"],added=["replaced","new"])
    d = w.bridge(a,b,change)
    assert d["removed"]==dict(old=3,replaced=-2)
    assert d["added"]==dict(replaced=4,new=-1)
    assert d["freed"]==dict(freed=2) and d["lost"]==dict(lost=5)
    assert d["resized"]==1 and d["delta"]==0
    with pytest.raises(AssertionError):
        w.bridge(a,b,dict(change,removed=["old"]))

import pytest

from yoyo.research_workspace.spike_goal import mac_anchor_miss as m


def case(end,n=1):
    return dict(end=end,trades=n,max_dd=.1,win=1,components={"net":end-1000.})


def test_summary_uses_own_denominator_and_checks_other_arm_only_noop():
    book = dict(case(1010.,2),accepted=[dict(event="x",net=20.),dict(event="y",net=-10.)])
    cases = dict(x=case(991.),y=case(1020.),z=case(1010.,2))
    stats = m.summary(book,cases)
    assert stats["losses"]==1 and stats["worst"]=="x"
    assert stats["resizing"]==1. and stats["actual"]["trades"]==2
    cases["z"]=case(1011.,2)
    with pytest.raises(AssertionError):
        m.summary(book,cases)


def test_same_failure_is_compared_even_when_only_one_arm_paid():
    a = dict(common=case(1000.),added=case(1010.),lost=case(980.))
    b = dict(added=case(995.),lost=case(1015.),common=case(1000.))
    assert m.contrast(a,b)==dict(count=3,better=1,tied=1,worst="added",minimum=-15.,maximum=35.)
    del a["common"]
    with pytest.raises(AssertionError):
        m.contrast(a,b)

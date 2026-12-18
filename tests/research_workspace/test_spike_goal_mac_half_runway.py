import pytest

from yoyo.research_workspace.spike_goal import mac_half_runway as m


def test_excursions_do_not_pay_a_terminal_target():
    weeks = [dict(end=3000,expiry=1),dict(end=40000,expiry=2)]
    out = m.limits(weeks,[2000,1000],120000,2000)
    assert out["first_excluded"]==1
    assert out["checkpoints"][0]["upper"]==80000
    assert out["checkpoints"][0]["minimum_equity"]==2500
    assert out["checkpoints"][-1]["upper"]==2000
    assert m.limits(weeks,[3000,40000],120000,120000)["first_excluded"] is None
    assert m.limits([weeks[1]],[1000],40000,1000)["first_excluded"]==0


def test_a_mismatched_or_overoptimistic_prefix_must_fail():
    weeks = [dict(end=1500,expiry=1),dict(end=4000,expiry=2)]
    for args in (([1400,2000],6000,3000),([1500,2000],5900,3000),([2000,1500],6000,3000)):
        with pytest.raises(AssertionError):
            m.limits(weeks,*args)

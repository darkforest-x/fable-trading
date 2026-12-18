import pytest

from yoyo.research_workspace.spike_goal import early_mac_capital as m


def test_matched_availability_may_differ_but_actual_terms_cannot():
    t = dict(event="V3/X/week/M2-A/900",draw=0,model="M2-A",symbol="X",time=3000000,score=55,
             last=8,net_r=0.8,end_i=12,price=10.,stop=9.,targets=[12.,14.],side=1,matches=2)
    prior = dict(tickets=[t])
    assert m.compare(prior,dict(tickets=[dict(t,matches=1)]))=={}
    with pytest.raises(AssertionError):
        m.compare(prior,dict(tickets=[dict(t,stop=8.)]))
    with pytest.raises(AssertionError):
        m.compare(prior,dict(tickets=[dict(t,net_r=0.7)]))

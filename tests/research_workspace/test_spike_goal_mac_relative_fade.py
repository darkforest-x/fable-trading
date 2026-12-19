import pytest

from yoyo.research_workspace.spike_goal import mac_relative_fade as m


def test_vote_is_not_a_trade_and_does_not_receive_costs_or_execution():
    t = dict(event="a",side=1,i=3,time=400,symbol="X",score=78,price=4.,net_r=2.,draw=0)
    assert m.probes([t,dict(t,draw=1)])==[dict(event="a",side=-1,i=3,time=400,symbol="X",draw=0)]
    assert t["side"]==1


def test_ties_can_fail_in_both_directions():
    a = dict(signal=123,symbol="X",own=1.,side=1,others=4,wins=2,keep=False)
    assert m.check({"x":a},{"x":dict(a,side=-1,wins=1)})==1
    with pytest.raises(AssertionError):
        m.check({"x":a},{"x":dict(a,side=-1,wins=3,keep=True)})


def test_recovered_is_limited_to_actual_new_admissions():
    acc = dict(prior_end=1040.,impact=dict(indirect=["b","c"],freed=-1.),
               accepted=[dict(event=k,net=v) for k,v in zip("abc",[20.,1.,-2.])])
    prior = dict(original=dict(end=1040.),counts=dict(missed=dict(peak=dict(minimum=12))))
    assert m.recovered(acc,prior)==dict(new=2,wins=1,net=-1.,needed=12)

import pytest

from yoyo.research_workspace.spike_goal import mac_peer_four as m


def test_membership_uses_only_original_clock_and_model():
    at = 100*m.o.QUARTER
    ticket = dict(side=1,time=at+m.o.FIVE,model="M4-A",draw=0)
    rows = [dict(ticket,event="a"),dict(ticket,event="b",model="M2-A"),dict(ticket,event="c"),
            dict(ticket,event="d"),dict(ticket,event="a",time=at-100,draw=1)]
    v = dict(keep=True,up=1,down=0,signal=at,side=1,clock=at)
    proof = dict(a=v,b=v,c=dict(v,keep=False,down=1),d=dict(v,keep=False,up=0,clock=None))
    assert m.select(dict(tickets=rows),proof)==({"a","b"},{"a"})
    for change in (dict(clock=at+1),dict(keep=False),dict(side=-1),dict(signal=at+1)):
        with pytest.raises(AssertionError):
            m.select(dict(tickets=rows),dict(proof,a=dict(v,**change)))


def test_spending_released_slots_changes_the_direct_contribution():
    a = dict(event="x",model="M4-A",net=40)
    old = dict(accepted=[a,dict(a,model="M1-A",event="m")])
    new = dict(accepted=[dict(a,net=36),dict(a,event="z",net=-50)],end=986)
    d = m.prior.changed(old,new)
    assert (d["prior_net"],d["resized"],d["released_net"])==(40,-4,-50)

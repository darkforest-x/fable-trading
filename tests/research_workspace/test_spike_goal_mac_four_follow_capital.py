import pytest

from yoyo.research_workspace.spike_goal import mac_four_follow_capital as m


def test_same_economic_plan_with_different_origin_requires_both_control_terms():
    terms = dict(symbol="A",side=-1,stop=3,price=2,targets=[1,.5],score=45,model="M3-B",matches=2)
    tickets = [dict(terms,event="old",draw=i,time=20+i,end_i=50+i,legs=[]) for i in range(3)]
    old = dict(tickets=tickets,alternative=[],instruments={"A":{"ohlc_sha256":"abc"}})
    requested = {i:dict(t,event="new") for i,t in enumerate(tickets)}
    rows,_ = m.strict(old)("A","abc",requested,0)
    assert all(t["event"]=="new" and t["reused_from"]=="old" for t in rows)
    requested[2]["stop"] = 3.01
    with pytest.raises(AssertionError):
        m.strict(old)("A","abc",requested,0)

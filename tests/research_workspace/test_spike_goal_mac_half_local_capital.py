import pytest

from yoyo.research_workspace.spike_goal import mac_half_local_capital as m


def test_same_contract_score_can_change_but_its_controls_cannot_move():
    row = dict(event="V4.2/e",symbol="X",arm="V4.2",t=10,side=1,entry_time=10+m.o.FIVE,model="M1-A",
               score=85,entry=5,expires=10+4*m.o.FIVE,levels=[4,6,7])
    t = dict(event=row["event"],symbol="X",price=5,side=1,score=75,model="M1-A",time=row["entry_time"],
             i=1,end_i=4,stop=4,targets=[6,7],draw=0)
    ctrl = dict(t,draw=1,time=77)
    book = dict(tickets=[t,ctrl],alternative=[ctrl],reused=[t["event"]])
    updated,delta = m.route.priority_view(book,[row])
    assert delta[t["event"]]==[75,85] and t["score"]==75
    assert m.audit(updated,updated,[row])==[t["event"]]
    moved = dict(updated,alternative=[dict(ctrl,time=78,score=85)])
    with pytest.raises(AssertionError):
        m.audit(updated,moved,[row])


def test_arm_prefix_does_not_mix_single_and_both():
    items = [dict(event=v+"/e") for v in ("V3",*m.ARMS)]
    assert m.subset(dict(tickets=items,alternative=items),"V4.2")["tickets"]==[items[1]]

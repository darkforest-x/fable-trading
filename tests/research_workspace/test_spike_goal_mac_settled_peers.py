from yoyo.research_workspace.spike_goal import mac_settled_peers as m


def test_no_payoff_or_clock_from_future_leg_in_proposal():
    t = dict(event="a",symbol="A",model="M1-C",side=1,score=55,net_r=1,draw=0,i=1,time=m.o.FIVE,
             last=3,legs=[dict(j=i,exit_time=i*m.o.FIVE) for i in (2,3)])
    rows = m.messages([t],[i*m.o.FIVE for i in range(4)])
    assert rows[0]["time"]==0 and rows[0].keys()=={"event","symbol","channel","kind","start","time"}
    assert rows[1]["time"]==3*m.o.FIVE and rows[1]["profitable"]


def test_native_asof_tie_self_expiry_and_never_rewrite_history(tmp_path):
    fill = dict(event="b",symbol="B",channel="M1-C/1",kind=0,time=5,profitable=True,score=60)
    ask = dict(event="q",symbol="A",channel="M1-C/1",kind=1,time=5,start=1)
    events = [dict(fill,event="prior",time=1,symbol="C"),dict(ask,event="first",time=3),
              dict(fill,event="a",score=30,profitable=False),fill,dict(fill,event="c",profitable=False),
              dict(fill,event="d",symbol="A",profitable=False),
              dict(fill,event="e",symbol="D",channel="M1-A/1",profitable=False),ask,
              dict(fill,event="f",time=6,profitable=False),dict(ask,event="later",time=7)]
    proof = m.replay(events,m.build(tmp_path))
    assert proof["first"]["wins"]==0 and proof["q"]==dict(signal=5,wins=1,losses=0,keep=True)
    assert not proof["later"]["keep"] and proof["later"]["losses"]==1
    assert m.join(events[:-2])["q"]==proof["q"]

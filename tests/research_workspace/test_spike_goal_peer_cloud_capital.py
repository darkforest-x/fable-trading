from yoyo.research_workspace.spike_goal import peer_cloud_capital as w


def test_peer_votes_use_decision_not_entry_and_keep_controls():
    b = dict(week="w",start=0,cutoff=w.p.DAY+2*w.o.QUARTER,expires=2*w.p.DAY,
             states={"ETH":"--","SOL":"+-"})
    data = dict(windows=dict(winter=dict(w="z")),packets=dict(z=b))
    t = dict(event="V3/ETH/w/M1-C/900",symbol="ETH",model="M1-C",side=1,
             time=w.p.DAY+2*w.o.QUARTER,draw=0)
    short = dict(t,event="V3/ETH/w/M1-D/900",model="M1-D",side=-1)
    control = dict(t,draw=1,time=0)
    book = dict(tickets=[t,short,control],alternative=[control])
    states = w.state(book,data,"winter")
    assert states[t["event"]]["aligned"] and not states[short["event"]]["aligned"]
    assert w.subset(book,{t["event"]})==dict(tickets=[t,control],alternative=[control])
    b["states"]["SOL"] = ".-"
    assert all(v["neutral"] for v in w.state(book,data,"winter").values())

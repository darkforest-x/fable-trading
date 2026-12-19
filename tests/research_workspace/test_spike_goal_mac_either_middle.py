import pytest

from yoyo.research_workspace.spike_goal import mac_either_middle as m


def arm(events,mode):
    links = {k:mode+k for k in events}
    proof = {k:dict(bottom=10,upper=u,mid=(10+u)/2,close=13,ready=0,crossing=m.o.QUARTER,
                    decision=2*m.o.QUARTER,keep=u<=16) for k,u in events.items()}
    return dict(links=links,proof=proof,parents={k:v for k,v in links.items() if proof[k]["keep"]})


def test_either_keeps_one_order_uses_whole_box_and_no_next_quote():
    a = arm({"x":16,"y":18,"z":12,"w":22},"a")
    b = arm({"x":15,"y":14,"z":19,"w":17},"b")
    assert m.union(a,b)=={"x":"ax","y":"by","z":"az"}
    b["proof"]["x"]["close"] = 14
    with pytest.raises(AssertionError):
        m.union(a,b)


def test_simultaneous_sweep_or_mixed_box_is_rejected():
    a = arm({"q":14},"single")
    for field,value in [("crossing",2*m.o.QUARTER),("mid",11),("ready",1)]:
        row = dict(a,proof={"q":dict(a["proof"]["q"],**{field:value})})
        with pytest.raises(AssertionError):
            m.qualify(row)


def test_existing_weekly_orders_and_their_controls_survive_increment():
    def group(key):
        return [dict(event=key,draw=i) for i in range(3)]
    earlier = group("H4")+group(m.chain.PREFIX+"A")
    extra = group(m.chain.PREFIX+"B")
    saved = dict(tickets=earlier,alternative=earlier[:1])
    merged = dict(tickets=extra+earlier,alternative=earlier[:1]+extra[:1])
    assert m.increment(saved,merged,{"B":1,"C":2},{"C":"H4"})=={m.chain.PREFIX+"B"}
    with pytest.raises(AssertionError):
        m.increment(saved,dict(merged,tickets=merged["tickets"][:-1]),{"B":1},{})

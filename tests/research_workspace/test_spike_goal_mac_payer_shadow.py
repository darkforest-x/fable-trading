import pytest

from yoyo.research_workspace.spike_goal import mac_payer_shadow as m


def test_unfunded_keeps_its_seat_until_release_and_controls_have_their_own_clock(tmp_path):
    grid = [m.o.FIVE*i for i in range(11)]
    def ticket(k,s,i,j,score=80,draw=0):
        return dict(event=k,symbol=s,score=score,i=i,time=grid[i],draw=draw,last=j,legs=[dict(j=j)])
    rows = [ticket("a","A",1,6),ticket("b","A",2,3),ticket("c","C",3,8),
            ticket("d","D",4,5),ticket("e","A",6,8),ticket("f","F",6,7,40)]
    exe = m.seat.build(tmp_path)
    eligible = set("bcdef")
    accepted,chosen = m.reserve(rows,eligible,grid,exe)
    assert accepted==set("ace") and [t["event"] for t in chosen]==["c","e"]
    controls = [ticket("a","A",7,9,draw=1)]+[dict(t,draw=1) for t in rows[1:]]
    control,picks = m.reserve(controls,eligible,grid,exe)
    assert control==set("bcde") and len(picks)==4
    early = [ticket("a","A",1,4)]+rows[1:]
    assert m.reserve(early,eligible,grid,exe)[0]==set("acde")


def test_payer_cannot_use_a_settlement_at_confirmation():
    t = dict(event="a",symbol="A",time=2*m.o.FIVE,side=-1,draw=0)
    book = dict(tickets=[t])
    v = dict(symbol="A",side=-1,signal=m.o.FIVE,settlement=1,rate=-0.01,keep=True)
    assert m.labels(book,{"a":v})=={"a"}
    for rate in (0,0.01,None):
        rec = dict(v,rate=rate,keep=False,settlement=0 if rate is None else 1)
        assert m.labels(book,{"a":rec})==set()
    with pytest.raises(AssertionError):
        m.labels(book,{"a":dict(v,settlement=m.o.FIVE)})

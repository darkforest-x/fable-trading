import pytest

from yoyo.research_workspace.spike_goal import mac_middle_seat as m


def test_only_original_compatible_seat_at_confirmation_is_eligible():
    t = dict(symbol="A",model="M4-A",side=1,time=10*m.o.FIVE,draw=0)
    book = dict(tickets=[dict(t,event=k) for k in "abc"]+[dict(t,event="a",draw=1,time=3*m.o.FIVE)])
    row = dict(signal=t["time"]-m.o.FIVE,held=["B"],keep=True)
    proof = dict(a=row,b=dict(row,held=["A"],keep=False),c=dict(row,held=["C","D"],keep=False))
    assert m.recover(book,proof)=={"a"}
    for bad in (dict(signal=t["time"]),dict(held=["A"]),dict(held=["A","A"],keep=False)):
        with pytest.raises(AssertionError):
            m.recover(book,dict(proof,a=dict(row,**bad)))


def test_post_allocation_influence_preserves_draw_ids_and_alternative_paths(monkeypatch):
    monkeypatch.setattr(m.chain.cp,"representatives",lambda ts:[])
    base = dict(tickets=[dict(event="old")],alternative=[])
    broad = dict(tickets=[dict(event="x",draw=d) for d in range(3)]+[dict(event="y")],
                 alternative=[dict(event="x",draw=1),dict(event="y")])
    out = m.joined(base,broad,["Seat/x"])
    assert [v["event"] for v in out["tickets"]]==["old","Seat/x","Seat/x","Seat/x"]
    assert out["alternative"]==[dict(event="Seat/x",draw=1)]
    assert broad["alternative"][0]["event"]=="x"

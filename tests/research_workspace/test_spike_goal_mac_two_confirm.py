import pytest

from yoyo.research_workspace.spike_goal import mac_two_confirm as m


def test_m2_without_new_model_or_clock():
    assert m.confirm(dict(event="V3/a",model="M2-A"))
    assert not m.confirm(dict(event="V3/b",model="M1-C"))
    assert not m.confirm(dict(event="V4.2/c",model="M2-A"))


def test_posthoc_occupation_observes_same_tick_exit_and_score_tie_break():
    a = dict(event="a",i=3,last=6,price=10,symbol="A",score=53,draw=0)
    b = dict(a,event="b",i=6,last=10,symbol="B")
    c = dict(b,event="c",symbol="A")
    d = dict(b,event="d",symbol="D")
    e = dict(b,event="e",symbol="A")
    book = dict(tickets=[e,d,c,b,a])
    account = dict(accepted=[dict(event=k,net=0.) for k in "abc"],skips=[["d","capacity"],["e","busy"]])
    r = m.inspect(book,account,{"b","c","d","e"},range(12))
    assert not r["b"]["occupied"] and len(r["c"]["occupied"])==1
    assert [x["event"] for x in r["d"]["occupied"]]==["b","c"]
    account["skips"][1][1] = "capacity"
    with pytest.raises(AssertionError):
        m.inspect(book,account,{"e"},range(12))

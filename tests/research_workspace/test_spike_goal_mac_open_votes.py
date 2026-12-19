import pytest

from yoyo.research_workspace.spike_goal import mac_open_votes as v


def test_no_self_vote_equal_time_or_duplicate_coin():
    rows = [dict(time=1,score=90,event="a",symbol="B",side=1),
            dict(time=2,score=40,event="b",symbol="B",side=-1),
            dict(time=2,score=50,event="c",symbol="B",side=1),
            dict(time=2,score=50,event="d",symbol="B",side=-1),
            dict(time=3,score=80,event="e",symbol="A",side=-1)]
    ask = dict(time=4,symbol="A",side=1)
    book = {r["event"]:r for r in rows}
    assert v.vote(book,ask)==dict(signal=4,side=1,up=1,down=0,keep=True)
    del book["c"]
    assert not v.vote(book,ask)["keep"]
    assert not v.vote({},ask)["keep"]
    with pytest.raises(AssertionError):
        v.vote(book,dict(ask,time=3))


def test_swift_retirement_precedes_signal_then_quote(tmp_path):
    rows = [dict(kind=2,time=1,score=50,symbol="B",event="b",side=1),
            dict(kind=2,time=2,score=20,symbol="B",event="x",side=-1),
            dict(kind=1,time=3,symbol="A",event="a",side=-1),
            dict(kind=0,time=4,symbol="B",event="x"),
            dict(kind=1,time=4,symbol="C",event="c",side=1),
            dict(kind=2,time=4,score=50,symbol="A",event="a",side=-1),
            dict(kind=1,time=5,symbol="D",event="d",side=1)]
    proof = v.replay(rows,v.build(tmp_path))
    assert proof["a"]["keep"] and proof["c"]["keep"]
    assert proof["d"]["up"]==proof["d"]["down"]==1 and not proof["d"]["keep"]

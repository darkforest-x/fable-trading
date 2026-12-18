import pytest

from yoyo.research_workspace.spike_goal import local_plus_four as mix


def book(rows,digest="market"):
    info = dict(start=0,bars=3,digits=2,ohlc_sha256=digest)
    return dict(window=[0,5],instruments={"ETH":info},tickets=rows,alternative=rows[:1])


def plan(event,model="M1-A",side=1,score=5):
    return dict(symbol="ETH",event=event,side=side,i=1,end_i=3,time=5,draw=0,
                price=10,targets=[11,12],stop=9,score=score,model=model)


def test_archived_streams_keep_their_separate_rules_and_native_tie_break():
    left = book([plan("V4.2-both/a"),plan("V4.2-both/b",side=-1),plan("V4.2/c")])
    right = book([plan("V3/d",score=9),plan("V3/e","M2-D"),plan("V4.2-both/f")])
    items,alt,dup = mix.combine(left,right)
    assert [t["event"] for t in items]==["V4.2-both/a","V3/d"]
    assert set(alt)=={("V4.2-both/a",0),("V3/d",0)}
    assert dup=={"V4.2-both/a":"V3/d"}


def test_unequal_ohlc_inputs_cannot_share_marks():
    with pytest.raises(AssertionError):
        mix.combine(book([]),book([],"mutated"))

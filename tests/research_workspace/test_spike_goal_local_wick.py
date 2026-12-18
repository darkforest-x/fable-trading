import pytest

from yoyo.research_workspace.spike_goal import local_wick as w


def test_anchor_is_an_isolated_native_choice():
    code = w.source("m15")
    assert code.count("useLastTest: lastTest")==2
    assert "_ lastTest: Bool = false" in code
    assert "RangeChanges(a.q,.bothSides,true)" in code
    assert "RangeChanges(a.q,.singleSide,true)" in code
    assert "let boxes = mode == .singleSide ? one : two" in code
    assert "precondition(current == direct.last)" in code
    with pytest.raises(AssertionError):
        w.source("m5")


def test_differences_preserve_changed_rows_and_warning_role():
    r = dict(event="a",model="M1-C",levels=[1,3,4],t=7)
    before = [r,dict(r,event="b"),dict(r,event="warning",model="M2-D")]
    after = [dict(r,t=9),dict(r,event="c")]
    assert w.compare(before,after)==dict(common=1,removed=["b"],added=["c"],changed=["a"])


def test_keep_only_equal_terms_and_priority_with_original_draws():
    from yoyo.research_workspace.spike_goal import local_wick_capital as cap
    a = dict(event="a",symbol="ETH",model="M1-C",side=1,entry_time=20,entry=3,expires=40,
             score=75,levels=[2,4,5])
    b,c = dict(a,event="b"),dict(a,event="c")
    keep,lost,added = cap.separate([a,b,c],[a,dict(b,score=80),dict(c,levels=[2,4,6])])
    assert keep=={"a"} and lost==added==["b","c"]
    def records(rows):
        return dict(instruments={},tickets=[dict(r,draw=i) for r in rows for i in (0,1,2)],alternative=[])
    merged = cap.combine(records([a,b,c]),records([dict(b,score=80)]),keep)
    assert [t["score"] for t in merged["tickets"]]==[75]*3+[80]*3

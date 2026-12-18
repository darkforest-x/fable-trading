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

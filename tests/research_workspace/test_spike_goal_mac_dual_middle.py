import pytest

from yoyo.research_workspace.spike_goal import mac_dual_middle as m


def test_native_source_diff_is_confined_to_mode():
    before,after = m.single.source(),m.source()
    assert before!=after
    assert before==after.replace("useLastTest:true,confirmationMode: .bothSides",
                                 "useLastTest:true,confirmationMode: .singleSide")
    assert "b.readyTime <= opening" in after and "bar.low < b.lower" in after


def test_strict_wick_and_prior_box():
    step = m.o.QUARTER
    row = dict(ready=step,t=2*step,previous=9,line=10-.618*2,low=8,upper=12,bottom=10)
    m.single.check(row,0,2*step)
    for invalid in [dict(low=row["line"]),dict(ready=2*step),dict(previous=row["line"]-.01)]:
        with pytest.raises(AssertionError):
            m.single.check(dict(row,**invalid),0,2*step)

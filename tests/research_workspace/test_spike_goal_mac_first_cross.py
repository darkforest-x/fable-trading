import pytest

from yoyo.research_workspace.spike_goal import mac_first_cross as m


def test_box_must_already_be_visible_at_the_open_and_wick_strictly_below():
    q = m.o.QUARTER
    row = dict(t=4*q,ready=3*q,upper=110,bottom=100,line=100-.618*10,low=93,previous=95)
    m.check(row,0,4*q)
    m.check(dict(row,previous=row["line"]),0,4*q)
    for change in (dict(ready=4*q),dict(low=row["line"]),dict(previous=93),dict(t=5*q)):
        with pytest.raises(AssertionError):
            m.check(dict(row,**change),0,4*q)


def test_native_source_uses_the_prior_hour_on_the_hour_boundary():
    code = m.source()
    assert "let opening = at - 900" in code and "floor(opening / 3600)" in code
    assert "closed(a.h,3600,via)" in code and "seen.insert(b.id)" in code
    assert "confirmationMode: .singleSide" in code

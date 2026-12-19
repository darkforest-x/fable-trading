import pytest

from yoyo.research_workspace.spike_goal import mac_upper_cross as u


def test_prior_closed_range_and_strict_wick():
    q = u.o.QUARTER
    top = 20+.618*10
    r = dict(t=2*q,ready=q,previous=top,upper=20,bottom=10,line=top,high=27)
    u.check(r,0,2*q)
    for delta in (dict(previous=27),dict(high=top),dict(ready=q+1),dict(t=3*q)):
        with pytest.raises(AssertionError):
            u.check(dict(r,**delta),0,2*q)


def test_swift_uses_preopen_chart_not_revised_pivot():
    body = u.source()
    assert "previous.close <= b.upper && bar.high > b.upper" in body
    assert "let opening = at - 900" in body and "b.readyTime <= opening" in body
    assert "previous.close >= b.lower" not in body and "crossUp" in body

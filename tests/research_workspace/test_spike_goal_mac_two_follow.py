import pytest

from yoyo.research_workspace.spike_goal import mac_two_follow as f


def test_hour_warmup_before_quarter_history_and_odd_ny_hour():
    h = f.STEP//2
    def series(unit,first):
        return [dict(t=i*unit-h,end=(i+1)*unit-h,l=9 if i==0 else 7,h=12 if i==0 else 15,c=13)
                for i in range(first,4*h//unit)]
    hours = series(h,0)
    early = f.candle(0,2*h,h,hours,series(h//4,8))
    assert early==dict(t=-h,end=h,l=7,h=15,c=13)
    q = series(h//4,0)
    assert f.candle(0,2*h,h,hours,q)==early
    q[2]["l"] = 6
    with pytest.raises(AssertionError):
        f.candle(0,2*h,h,hours,q)
    for start,at in ((0,h),(h,4*h),(2*h,2*h)):
        with pytest.raises(AssertionError):
            f.candle(start,at,h,hours,q)

import pytest

from yoyo.research_workspace.spike_goal import mac_daily_structure as m


def test_daily_utc_prefix_keeps_only_closed_auxiliary_bars():
    def rows(step):
        return [{"time":i} for i in range(0,3*86400,step)]
    feed = dict(days=rows(86400),four=rows(14400),btc=rows(3600),first=86400,end=3*86400)
    part = m.clipped(feed,2*86400)
    assert [len(part[k]) for k in ("days","four","btc")]==[2,12,48]
    assert len(feed["days"])==3
    with pytest.raises(AssertionError):
        m.clipped(feed,86401)


def test_retain_historical_disagreement_but_reject_it_in_study():
    hours = [(i*m.old.H,1,3,0.5,2,1) for i in range(24)]
    day = (0,1,3,0.5,2,24)
    assert m.audit([day],hours,0)==[]
    other = (0,1,3.1,0.5,2,24)
    assert m.audit([other],hours,2*m.STEP)[0]["daily"]==other[1:5]
    with pytest.raises(ValueError):
        m.audit([other],hours,m.STEP)
    with pytest.raises(AssertionError):
        m.audit([day],hours[:-1],0)

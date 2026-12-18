import pytest

from yoyo.research_workspace.spike_goal import radar as r


def event(**kw):
    row = dict(model="M1-C", side=1, stop=98., mid=105., target=110., close=100.,
               t=r.HOUR, plan_time=0, expires=2*r.HOUR, score=70)
    return dict(row, **kw)


def test_native_plans():
    assert r.levels(event(), 101., .002) == [98., 105., 110.]
    assert r.levels(event(model="M4-A"), 101., .002) == [98., 110., 110.]
    assert r.levels(event(model="M2-A"), 101., .002) == [98., 107., 110.]
    assert r.levels(event(model="M2-A"), 103., .002) is None
    assert r.levels(event(model="M1-D", side=-1, stop=110., mid=95., target=90.),
                    101., .002) == [110., 95., 90.]
    assert r.levels(event(), 105., .002) is None
    with pytest.raises(ValueError):
        r.levels(event(model="M3-A"), 100., .002)


def test_no_chasing():
    assert r.reason(event(), .002) is None
    assert r.reason(event(plan_time=-1), .002) == "stale_retest"
    assert r.reason(event(model="M4-A", msb=r.HOUR-1), .002) == "stale_break"
    assert r.reason(event(model="M2-A", msb=r.HOUR), .002) is None
    assert r.reason(event(score=None), .002) == "no_score"
    assert r.reason(event(expires=r.HOUR+r.o.FIVE), .002) == "expired"
    assert r.reason(event(stop=99.9), .002) == "insufficient_room"
    assert r.reason(dict(model="M3-B"), .002) == "no_plan"


def test_prior_skip_cannot_be_refilled():
    t = r.o.PERIODS["primary"][0] + r.HOUR
    rows = [event(t=t, event="a"), event(t=t+r.HOUR, plan_time=t, event="a")]
    r.decisions([dict(period="primary", week="w", expires=t+2*r.HOUR, rows=rows)], None, .002)
    assert [x["skip"] for x in rows] == ["stale_retest", "repeat"]

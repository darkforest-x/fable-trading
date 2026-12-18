import pytest

from yoyo.research_workspace.spike_goal import pending_zone as p


def test_native_chart_and_quote_evaluators_are_distinct():
    text = p.source()
    assert "evaluatePendingZoneTouch" in text and "evaluatePendingDeepRetest15m" in text
    assert "let q = closed(a.q,900,t)" in text and "let px = a.prices[" in text
    assert "start+300" in text and "suffix(220)" in text
    assert "struct Observer" not in text


def test_pending_entry_requires_later_quote_and_unchanged_risk():
    at = p.radar.HOUR
    a = dict(watch="w",t=at,deadline=2*at,side=1,symbol="ETH",model="M1-C",breadth=1,
             stop=8,mid=11,target=12)
    finish = dict(watch="w",arm="Zone5",reason="trigger",t=at+p.o.FIVE)
    r = dict(a,**finish,msb=at,origin=0)
    sample = dict(watches=[a],rows=[r],terminal=[finish])
    p.validate(sample,0,2*at)
    for bad in (dict(r,stop=9),dict(r,msb=r["t"]),dict(r,breadth=2)):
        with pytest.raises(AssertionError):
            p.validate(dict(sample,rows=[bad]),0,2*at)
    with pytest.raises(AssertionError):
        p.validate(dict(sample,terminal=[finish,finish]),0,2*at)


def test_only_entry_time_changes_between_shared_watches():
    from yoyo.research_workspace.spike_goal import pending_zone_capital as pc
    base = dict(watch="w",symbol="ETH",msb=10,model="M1-C",side=1,breadth=1,levels=[1,2,3],
                arm="Deep15",t=50)
    second = dict(base,t=20,arm="Zone5")
    data = pc.cohorts([base,second,dict(second,watch="x")])
    assert data["only_zone"]==["x"] and data["timing"]=={"earlier":1}
    with pytest.raises(AssertionError):
        pc.cohorts([base,dict(second,levels=[.5,2,3])])


def test_original_tradability_calendar_required():
    from yoyo.research_workspace.spike_goal import pending_zone_capital as pc
    a = dict(symbols=["ETH"],windows={"x":[1,2]})
    first = {"ETH":{"5m":1}}
    assert pc.attach_coverage(a,dict(a,first=first))["first"]==first
    with pytest.raises(AssertionError):
        pc.attach_coverage(a,dict(a,first={}))

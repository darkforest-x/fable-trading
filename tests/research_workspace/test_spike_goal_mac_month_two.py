import pytest

from yoyo.research_workspace.spike_goal import mac_month_two as m


def test_widen_observation_only_at_capture():
    assert m.source().replace(" || pair.1.kind == .m2a","")==m.old.source()
    assert m.scan.__globals__["STEP"]==43200000
    assert m.scan.__globals__["clipped"] is m.old.clipped


def test_m4_witness_and_same_input_required_even_when_only_trading_m2():
    a = dict(model="M4-A",side=1,rank=2)
    b = dict(model="M2-A",side=1,rank=1)
    prior = dict(sha="feed",month="m",ready=1,until=2,clocks=1,checked=1,anchors={},missing=[],rows=[a])
    rec = dict(prior,rows=[b,a])
    assert m.separate(rec,prior)["rows"]==[b]
    for wrong in (dict(rec,sha="changed"),dict(rec,rows=[b,dict(a,rank=1)]),dict(rec,rows=[a,dict(b,side=-1)])):
        with pytest.raises(AssertionError):
            m.separate(wrong,prior)

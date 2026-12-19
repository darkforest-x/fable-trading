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


def test_only_fresh_h12_m2_a_and_delayed_two_r_paid_within_original_week():
    from yoyo.research_workspace.spike_goal import mac_month_two_capital as cap
    t = m.o.millis("2026-12-17")
    r = dict(t=t,arm="V3",model="M2-A",side=1,msb=t,plan_time=t-m.STEP,origin=t-2*m.STEP,
             close=11,reference=11,entry_time=t+m.o.FIVE,entry=12,stop=10,target=18,levels=[10,16,18],
             expires=cap.chain.WINDOWS["recent"][1])
    cap.verify(r,"recent")
    for change in (dict(msb=t-1),dict(model="M4-A"),dict(levels=[10,13,18]),dict(entry_time=t),dict(expires=t+m.STEP)):
        with pytest.raises(AssertionError):
            cap.verify(dict(r,**change),"recent")

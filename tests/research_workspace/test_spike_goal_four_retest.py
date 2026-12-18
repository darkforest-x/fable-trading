"""Verify a closed quarter cannot create a new 4H origin or be backfilled."""
import pytest

from yoyo.research_workspace.spike_goal import four_retest as f


def test_advance_retains_last_full_four_hour_close_and_anchor_checks():
    source = f.source()
    assert source.count("m15Candles: sub")==2 and source.count("cutoffTime: tick")==2
    assert "cut + step - 900" in source and "guard at > left" in source
    assert "original.msbConfirmedTime == a.msbConfirmedTime" in source
    assert "original.originPrice == a.originPrice" in source
    assert "if !isMonday && at > left" in source
    assert source.count("closed(reference.h, 3600, at)")==1


def test_earlier_disqualified_quote_replaces_one_later_plan():
    at = 9*f.radar.HOUR
    row = dict(arm="V3",model="M1-C",t=at,msb=8*f.radar.HOUR,origin=f.h.STEP,close=7,
               reference=7,plan_time=at-f.o.QUARTER,skip="insufficient_room")
    earlier = f.change({"e":dict(t=12*f.radar.HOUR)},{"e":row})
    assert earlier["e"]["previous"]=="eligible" and earlier["e"]["outcome"]=="insufficient_room"
    for invalid in (dict(row,msb=at),dict(row,plan_time=at),dict(row,model="M2-D")):
        with pytest.raises(AssertionError):
            f.checked(invalid)
    with pytest.raises(AssertionError):
        f.change({"e":dict(t=at-f.o.QUARTER)},{"e":row})


def test_identical_cohort_keeps_original_draws_and_adverse_path_only_on_exact_terms():
    from yoyo.research_workspace.spike_goal import four_hour_capital as h
    t = dict(event="X",side=1,symbol="B",time=100,score=33,model="M1-C",matches=1,draw=0,
             price=99,stop=93,targets=[104,106],end_i=101)
    control = dict(t,draw=1,time=34)
    old = dict(tickets=[t,control],alternative=[control],instruments={"B":dict(ohlc_sha256="test")})
    def missing(sym,digest,pending,offset):
        return list(pending.values()),[]
    copy = h.same_cohort(old,missing)
    assert copy("B","test",dict(a=t,b=dict(control,time=72)),0)==([t,control],[control])
    revised = dict(t,stop=95)
    assert copy("B","test",dict(a=revised),0)==([revised],[])
    with pytest.raises(AssertionError):
        copy("B","other",dict(a=t),0)

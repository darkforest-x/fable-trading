import pytest

from yoyo.research_workspace.spike_goal import mac_two_retest as e


def test_h2_parent_context_frozen_at_the_previous_even_hour():
    text = e.source()
    assert "let step = CandlePeriod.h2.seconds" in text
    assert text.count("closed(reference.h, 3600, at)")==1
    assert text.count("nativeH4Candles: closed(a.f, 14400, at)")==1
    assert text.count("m15Candles: sub")==text.count("cutoffTime: tick")==2
    assert "cut + step - 900" in text and "original.msbConfirmedTime == a.msbConfirmedTime" in text
    assert "original.deepRetestPrice == a.deepRetestPrice" in text


def test_no_later_retry_if_first_intermediate_quote_fails():
    h = e.two.radar.HOUR
    q = e.o.QUARTER
    row = dict(arm="V3",model="M1-C",t=11*h+3*q,msb=10*h,origin=6*h,close=3,reference=3,
               plan_time=11*h+2*q,skip="insufficient_room")
    delta = e.change({"a":dict(t=12*h)},{"a":row})["a"]
    assert delta["previous"]=="eligible" and delta["outcome"]=="insufficient_room"
    for revise in (dict(msb=11*h),dict(origin=7*h),dict(t=12*h,plan_time=12*h-q),dict(model="M4-A")):
        with pytest.raises(AssertionError):
            e.checked(dict(row,**revise))
    with pytest.raises(AssertionError):
        e.change({"a":dict(t=10*h)},{"a":row})

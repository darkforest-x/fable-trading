import pytest

from yoyo.research_workspace.spike_goal import chart_half as h


def test_30m_formation_unaffected_by_partial_last_bar():
    a = dict(time=0,open=5,close=4,low=2,high=7,volume=10,confirmed=True)
    b = dict(a,time=900,open=4,close=9,low=3,high=10,volume=2)
    c = dict(b,time=1800,close=111)
    assert h.bars([a,b,c])==h.bars([a,b])==[dict(a,close=9,high=10,volume=12)]
    for bad in (dict(b,time=1800),dict(b,confirmed=False)):
        with pytest.raises(AssertionError):
            h.bars([a,bad])


def test_native_half_hour_chart_keeps_external_references():
    body = h.source()
    assert "evalPeriod: .m30, m15Candles: q" in body
    assert "period: .m30, candles: bars" in body
    assert "nativeH4Candles: closed(a.f, 14400, at)" in body
    assert "compute(candles: closed(a.h, 3600, at), period: .h1" in body
    assert "rangePeriod: .h1" in body and "h4.last" not in body

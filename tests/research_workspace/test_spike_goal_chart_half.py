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


def test_half_hour_comparison_uses_warning_only_reference():
    from yoyo.research_workspace.spike_goal import chart_half_capital as cap
    item = dict(event="V3/test",model="M1-C",draw=0,matches=0)
    base,limits,accounts = {},{},{arm:{} for arm in cap.chart.ARMS}
    for label,ts in cap.cc.groups([item]):
        base[label],limits[label] = {},{}
        for arm in cap.chart.ARMS:
            base[label][arm] = dict(account=dict(candidates=0,trades=0,end=1000,max_dd=0,highest=1000))
            accounts[arm][label] = dict(candidates=len(ts) if arm=="V3" else 0,trades=0,
                                         win=0,max_dd=0,end=1000,prior=dict(end=980))
            limits[label][arm] = dict(peak=1001)
    cap.attach(dict(tickets=[item],accounts=accounts,limits=limits),base)
    assert accounts["V3"]["all"]["prior"]["end"]==1000
    assert accounts["V3"]["all"]["before_warning_15m"]["end"]==980

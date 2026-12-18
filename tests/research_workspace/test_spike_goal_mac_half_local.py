import pytest

from yoyo.research_workspace.spike_goal import mac_half_local as m


def test_range_selection_and_automatic_auxiliary_route():
    source = m.source()
    assert source.count("m15Candles: q")==3 and source.count("rangePeriod: .m30")==2
    assert "fixedH1OnLowerPeriods = false" in source
    assert "compute(candles: bars, period: .m30" in source
    assert "closed(reference.h, 3600, at)" in source and "closed(a.f, 14400, at)" in source
    assert "m15Candles: []" not in source


def test_v3_and_decision_times_must_stay_identical():
    old = dict(period="x",week="w",half_sha="a",decisions=4,evaluated=12,history_checks=8,
               rows=[dict(arm="V3",t=11),dict(arm="V4.2",t=12)])
    m.check(old,dict(old,rows=old["rows"][:1]))
    for changes in (dict(rows=[]),dict(half_sha="z"),dict(week="w2")):
        with pytest.raises(AssertionError):
            m.check(old,dict(old,**changes))

import pytest

from yoyo.research_workspace.spike_goal import chart_mac_half as m


def test_desktop_routing_applies_only_to_structure_chart():
    text = m.source()
    assert text.count("m15Candles: q")==1
    assert "evalPeriod: .m30, m15Candles: q" in text
    assert "candles: bars, ranges: ranges, m15Candles: []" in text
    assert "candles: bars, ranges: Array(ranges.suffix(1)), m15Candles: []" in text
    assert "history_checks" in text and "history_diffs" in text


def test_independent_v3_parity_and_history_count():
    row = dict(arm="V3")
    a = dict(week="w",period="p",half_sha="x",decisions=1,evaluated=3,rows=[row])
    b = dict(a,history_checks=2,history_diffs=0,rows=[row,dict(arm="V4.2")])
    assert m.compare([a,a],[b,b])==dict(checks=2,differences=0)
    with pytest.raises(AssertionError):
        m.compare([a],[dict(b,rows=[])])

import pytest

from yoyo.research_workspace.spike_goal import mac_add_half as m


def test_original_mac_h1_reference_omits_auxiliary_on_v4_only():
    src = m.mac.source()
    assert src.count("m15Candles: []")==2 and src.count("m15Candles: q")==1
    assert "compute(candles: closed(a.h, 3600, at), period: .h1" in src
    assert src.count("rangePeriod: .h1")==2


def test_prefix_includes_last_observable_and_all_ranked_rows():
    full = dict(history_checks=6,rows=[dict(t=1),dict(t=2),dict(t=2),dict(t=3)])
    part = dict(history_checks=4,decisions=2,rows=full["rows"][:3])
    assert m.clipped(full,part,2)==3
    for bad in (dict(part,rows=full["rows"]),dict(part,rows=full["rows"][:2]),dict(part,decisions=1)):
        with pytest.raises(AssertionError):
            m.clipped(full,bad,2)

import pytest

from yoyo.research_workspace.spike_goal import mac_two_summer as m


def test_hindsight_export_is_aggregate_only():
    a = dict(trades=1,win=1,end=1050,highest=1050,max_dd=.01,components={"net":50},
             stress={"end":1050},accepted=[{"event":"x"}],skips=[])
    sample = m.summary(a)
    assert "accepted" not in sample and "skips" not in sample and sample["end"]==1050
    with pytest.raises(AssertionError):
        m.summary(dict(a,skips=[["z","capacity"]]))


def test_transient_peaks_cannot_finance_later_closed_weeks():
    blocks = [dict(peak=99000,end=1100),dict(peak=80000,end=50000)]
    bound = m.week.frontier(blocks)
    assert bound["peak"]==99000 and bound["end"]==pytest.approx(55000)
    assert bound["minimum_profitable_prior_weeks"] is None

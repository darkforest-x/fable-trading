import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import mac_v6_window_edges as study


def test_once_past_the_drawdown_limit_recovery_cannot_make_a_prefix_qualify():
    times = np.arange(6)
    marks = np.array([100., 200., 220., 110., 210., 240.])
    result = study.crossings(times, marks, 200., .5)
    assert result["first"] == result["last"] == 2 and result["first_breach"] == 3
    assert result["counts"] == 1 and result["above"] == 3
    assert not result["terminal"] and result["final_run"] == 0


def test_final_run_is_separate_from_the_first_crossing():
    t = np.arange(6)
    x = study.crossings(t, np.array([100., 201., 200., 230., 202., 210.]), 200., .501)
    assert x["first"] == 1 and x["entries"] == 2 and x["last_failure"] == 2
    assert x["final_run"] == 3 and x["terminal"]
    assert study.crossings(t, np.ones(6))["first"] is None


def test_a_peak_before_the_common_interval_can_drive_the_total_drawdown():
    t = np.arange(6)
    nav = np.array([100., 200., 130., 90., 150., 100.])
    common = study.split(t, nav, 2, 5)
    assert common["carried_dd"] == pytest.approx(.55)
    assert common["local_dd"] == pytest.approx(1-100/150)
    assert (common["carried_peak"], common["carried_trough"]) == (1, 3)
    assert (common["local_peak"], common["local_trough"]) == (4, 5)
    assert common["change"] == -30.


def test_control_identity_is_not_equality_of_timestamps_or_paths():
    segment = dict(before=1000., growth=0., change=0.)
    row = dict(common=segment, edge=segment, baseline=dict(end=1000.), events=["k"], funded=["k"])
    nav = np.ones(166*288+1)
    stats = study.compare(row, row, nav, nav, [{"k": {"time": 1}}, {"k": {"time": 2}}])
    assert stats["same_marks"] and stats["overlap"]["funded"]["same_time"] == 0

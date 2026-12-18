"""Synthetic path and timing checks for the OKX26 native replay."""
import numpy as np

from yoyo.research_workspace.playbook_recovery.replay import (
    aggregate, clock, matched, passage, wait_labels,
)


def tape(n):
    return np.column_stack([np.arange(n, dtype=float) * 300, np.tile([100, 101, 99, 100, 1], (n, 1))])


def test_touch_order_and_unresolved_double_touch():
    m = tape(6)
    assert passage(m, 110, 90)["first"] == "neither"
    m[4, 3] = 90
    assert passage(m, 110, 90)["first"] == "sweep"
    m[4, 2] = 110
    assert passage(m, 110, 90)["first"] == "same_bar"
    m[1, 2] = 110
    assert passage(m, 110, 90) == {"first": "mid", "mid_time": 300, "sweep_time": 1200}


def test_hold_counts_only_15m_closes_including_confirmation():
    r = dict(mid=110, extreme=90, low=98)
    m = tape(6)
    m[0, 3:5] = 97
    m[2, 3:5] = 98
    assert wait_labels(m, r) == dict(wait_bars=2, lost_closes=0, wick_bars=1,
                                      first_loss=None, wait_first="neither")
    m[5, 3:5] = 96
    assert wait_labels(m, r)["first_loss"] == 1800
    m[1, 2] = 112
    assert wait_labels(m, r)["wait_first"] == "mid"


def test_matching_exact_clock_and_disjoint_whole_event_path():
    m = tape(30)
    m[11, 2] = 113  # Before the signal close.
    m[12, 3] = 90
    q = aggregate(m, 3)
    keys = np.ones((10, 3))
    r = dict(mid=110, extreme=90, t4=2700)
    obs = matched(m, q, keys, 0, r, 3600, 5400)
    assert obs["first"] == "sweep" and obs["controls"] == 4
    assert obs["random_mid"] == obs["random_sweep"] == 0
    keys[[0, 5, 6], [0, 1, 2]] = 2
    assert matched(m, q, keys, 0, r, 3600, 5400)["controls"] == 1
    assert matched(m, q, keys, 0, r, 3600, 9900) is None
    assert matched(m, q, keys, 0, r, 5400, 5400) is None


def test_volatility_does_not_see_future_returns():
    q = aggregate(tape(11000 - 2), 3)
    q[:, 4] += np.sin(np.arange(len(q)) / 30)
    original = clock(q)
    q[3100:, 4] *= 3
    np.testing.assert_array_equal(original[:3100], clock(q)[:3100])

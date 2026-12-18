"""Synthetic first-passage and matching checks for the fixed V3 extension study."""
import numpy as np
import pytest

from yoyo.research_workspace.playbook_recovery.extension import controls, measure, rates, targets


def tape(n=6):
    return np.column_stack([np.arange(n) * 300, np.tile([100, 101, 99, 100, 1], (n, 1))])


def test_wick_exact_level_is_not_a_close_above_and_levels_are_not_sorted():
    levels = targets(dict(high=110, mon_low=90, mon_high=120))
    m = tape()
    m[0, 2] = 110
    m[2, 2:5] = [110, 99, 110]
    data = measure(m, levels, 80)
    assert data["v4_high"]["touch"] == 0 and data["v4_high"]["close"] is None
    assert data["v3_mid"]["close"] == 900 and not data["monday_high"]["touch_first"]


def test_same_bar_sweep_and_touch_unresolved_but_close_is_after_low():
    m = tape()
    m[2, 2:5] = [125, 80, 123]
    data = measure(m, [110, 115, 120], 80)
    assert data["monday_high"]["dual"]
    assert not data["v4_high"]["touch_first"] and not data["v4_high"]["close_first"]
    m[2, 3], m[3, 3] = 99, 80
    assert measure(m, [110, 115, 120], 80)["v4_high"]["close_first"]
    with pytest.raises(ValueError):
        measure(m[1:], [110, 115, 120], 80)


def test_controls_exclude_the_wait_and_match_each_dimension():
    q = tape(10)
    q[:, 0] *= 3
    keys = np.ones((10, 3))
    assert controls(q, keys, 3, 0, 2700, 5400).tolist() == [0, 5, 6, 7]
    keys[[0, 5, 6], [0, 1, 2]] = 2
    assert controls(q, keys, 3, 0, 2700, 5400).tolist() == [7]


def test_prehit_is_distinct_from_new_close_and_unmatched_is_retained():
    rows = []
    for prior, n, hit in [(0, 2, True), (None, 0, False), (None, 3, True)]:
        p = dict(touch_first=hit, close_first=hit, dual=False, random_touch_first=.25,
                 random_close_first=.15)
        rows.append(dict(wait={"v4_high": dict(touch=prior, close=None)},
                         after=dict(controls=n, v4_high=p)))
    assert rates(rows, "after", "v4_high", "touch") == dict(
        n=2, hits=1, matched_n=1, matched_hits=1, random=.25, dual=0)
    assert rates(rows, "after", "v4_high", "close")["n"] == 3

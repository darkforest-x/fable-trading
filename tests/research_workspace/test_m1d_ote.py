"""Closed-bar OTE causality and setup invariants."""

import numpy as np

from yoyo.research_workspace.m1d_ote import anchors, order_level, rejections, streak


def test_new_low_is_available_next_period_only():
    prior = np.array([10000])
    lows = np.array([[9000, 8700, 6000]])
    base = anchors(prior, lows)
    assert base.tolist() == [[10000, 9000, 8700]]
    assert order_level(base, 11000, 620).tolist() == [[10620, 10240, 10126]]
    assert order_level(base, 11000, 705)[0, 0] == 10705
    assert order_level(101, 103, 705) == 103
    lows[0, 1:] = 1
    np.testing.assert_array_equal(anchors(prior, lows)[:, :2], base[:, :2])


def test_cannot_self_arm_on_bar_low_or_after_invalidation():
    bars = np.array(
        [[[105, 104, 105]], [[106, 106, 108]], [[90, 99, 90]], [[100, 101, 101]]]
    )

    def check(mid):
        return rejections(bars, anchors(np.array([100]), bars[2]), 110, 108, mid, 111)

    a, d, hit = check(85)
    assert hit.tolist() == [[3, 1, 1]]
    assert d.tolist() == [[False, True, True]]
    assert a.tolist() == [[False, False, True]]
    a, d, _ = check(90)
    assert not (a | d).any()


def test_zone_touch_waits_for_completed_red_close():
    bars = np.array(
        [[[105, 106, 108]], [[108, 109, 109]], [[104, 105, 103]], [[106, 108, 105]]]
    )
    a, d, _ = rejections(bars, np.array([[100, 100, 100]]), 110, 109, 90, 111)
    assert a.tolist() == d.tolist() == [[False, False, True]]
    assert streak(np.array([True, True, False, True])) == 2
    assert streak(np.array([], bool)) == 0


def test_independent_raw_prefix_excludes_post_anchor_low():
    import pytest
    from yoyo.research_workspace.audit_m1d_ote import before_touch

    lows = np.array([120.0, 103.0, 99.0, 98.0, 93.0, 90.0, 86.0, 70.0])
    assert before_touch(lows, 1, 1, 0.01, 102.0) == 10200
    assert before_touch(lows, 1, 4, 0.01, 102.0) == 9300
    with pytest.raises(ValueError):
        before_touch(lows, 1, 3, 0.01, 102.0)

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import radar_protected as b


def test_no_cut_through_overlapping_positions():
    rng = np.random.default_rng(20261219)
    for n in (0, 1, 8, 20, 60):
        items = [dict(i=int(rng.integers(0, 100)), key=str(j),
                      factors=np.sort(1+rng.random(rng.integers(1, 7)))) for j in range(n)]
        segmented = b.ceiling(items)
        unbroken = b.room.evaluate(items)
        for k in unbroken:
            assert unbroken[k] == pytest.approx(segmented[k])


def test_stop_touch_at_exact_reuse_clock():
    items = [dict(i=i, key=str(i), factors=np.array([1., 1.25])) for i in (0, 0, 2, 2)]
    assert b.ceiling(items)["blocks"] == 2
    assert b.ceiling(items)["two_slot"] == pytest.approx(1.25**4)


def test_label_uses_global_offset_and_retains_parent_identity():
    t = dict(i=5, end_i=7, price=10, stop=9, side=1, risk=1, event="a", draw=2, matches=2, last=6, net_r=-1.1)
    data = np.array([[10, 90, 1, 10], [10, 11, 9, 10], [10, 100, 8, 30]])
    v = b.label(t, data, np.zeros(3), 5)
    assert v["cut"] == 6 and v["draw"] == 2 and v["stop_touch"]
    assert v["generous_factor"] == pytest.approx(1.01)

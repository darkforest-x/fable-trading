"""Decision clock, gap, sweep identity and immutable order checks."""

import numpy as np
import pytest

from yoyo.research_workspace.m1_touch import (
    CUT,
    DAY,
    STEP,
    H,
    first_touches,
    ms,
    prepare,
    quarters,
    visible,
    weeks,
)


def test_touch_is_first_same_side_inclusive_never_forward():
    ts = np.arange(600) * STEP
    h, l = np.full(len(ts), 110.0), np.full(len(ts), 100.0)
    h[288], h[590], l[599] = 116.18, 130, 93.82
    hits = first_touches(ts, h, l, 0)
    assert hits == {-1: ts[288], 1: ts[599]}
    assert not visible(hits[1], ts[599])
    assert visible(hits[1], ts[599] + STEP)
    assert visible(hits[-1], ts[288] + DAY)
    assert not visible(hits[-1], ts[599])
    assert first_touches(ts[:590], h[:590], l[:590], 0)[1] == -1
    with pytest.raises(ValueError):
        first_touches(ts[1:], h[1:], l[1:], 0)


def test_no_bridging_subbar_or_dst_or_split():
    ts = np.array([0, 1, 2, 3, 5, 6, 7, 8]) * STEP
    x = np.arange(len(ts)) + 1.0
    rows = quarters(ts, (x, x, x, x))
    assert rows.tolist() == [[0, 1, 3, 1, 3], [1800, 6, 8, 6, 8]]
    calendar = weeks(ms("2026-12-14T05:00:00Z"))
    assert {(b - a) // H for a, b, _ in calendar} == {167, 168, 169}
    assert not any(a < CUT < b for a, b, _ in calendar)
    assert calendar[-1][2] == "2026-12-07"


def test_order_geometry_does_not_use_membership():
    base = {
        "side": -1,
        "entry_i": 0,
        "end_i": 1,
        "entry_ms": STEP,
        "status": "confirmed",
        "raw_stop": 110.2,
        "raw_target": 90.0,
        "signal_close": 100.0,
    }

    def align(x, tick, decimals, mode):
        return np.ceil(x) if mode == "ceil" else np.floor(x)

    for flag in (True, False):
        rows = [{**base, "on_list": flag} for _ in range(2)]
        fills = prepare(rows, [STEP], [100.0], 1, 0, align)
        assert len(fills) == 1 and fills[0]["stop"] == 111.0
        assert rows[1]["status"] == "duplicate"

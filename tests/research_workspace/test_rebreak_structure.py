"""Causal geometry and paired inference tests for the three R2 contrasts."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace import rebreak_structure as rs

H = rs.H


def test_defended_wick_uses_only_new_known_line_and_completed_hour():
    line = {
        "a_ms": 0,
        "b_ms": H,
        "a_price": 10.0,
        "b_price": 11.0,
        "known_ms": 3 * H,
        "retired_ms": -1,
    }
    t = np.arange(8) * H
    low = np.array([12.0, 12.0, 13.0, 12.0, 13.0, 16.0, 15.0, 10.0])
    close = low + 3
    assert rs.defended_wicks("X", line, t, low, close, 6 * H) == (1, 3)
    assert rs.defended_wicks("X", line, t, low, close, 7 * H) == (2, 4)
    close[3] = 12.5
    assert rs.defended_wicks("X", line, t, low, close, 6 * H) == (0, 3)
    assert rs.defended_wicks("X", line, t, low, close, 3 * H) == (0, 0)
    with pytest.raises(ValueError, match="Missing"):
        rs.defended_wicks("X", line, np.delete(t, 4), low, close, 6 * H)


def test_box_excludes_pre_break_and_trigger_prices():
    t = np.arange(5) * H
    high = np.array([100.0, 13.0, 14.0, 15.0, 111.0])
    low = np.array([1.0, 10.0, 12.0, 14.0, 1.0])
    assert rs.box_width(t, high, low, H, 4 * H, 2.0) == 2.5
    with pytest.raises(ValueError, match="Invalid hourly"):
        rs.box_width(np.delete(t, 2), high, low, H, 4 * H, 2.0)
    with pytest.raises(ValueError, match="ATR"):
        rs.box_width(t, high, low, H, 4 * H, 0.0)


def test_cut_uses_only_complete_early_rows_and_keeps_ties_in_reference():
    f = pd.DataFrame(
        {
            "excluded": ["", "", "", "missing", ""],
            "split": ["IS"] * 4 + ["OOS"],
            "slope": [1, 2, 3, 99, 100],
            "box": [1, 2, 3, 99, 100],
            "touch": [0, 1, 0, 1, 2],
        }
    )
    steep, median = rs.membership(f, "slope")
    assert median == 2 and steep.tolist() == [False, False, True, True, True]
    tight, median = rs.membership(f, "box")
    assert median == 2 and tight.tolist() == [True, False, False, False, False]
    touched, cut = rs.membership(f, "touch")
    assert cut is None and touched.tolist() == [False, True, False, True, True]


def test_week_cluster_keeps_common_movement_and_reports_adjusted_contrast():
    f = pd.DataFrame(
        {
            "week": [1, 1, 2, 2, 3, 3],
            "arm": [True, False] * 3,
            "signal_r": [4.0, 2.0, 6.0, 4.0, 8.0, 6.0],
            "excess_r": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        }
    )
    cfg = {"seed": 123, "draws": 1000, "comparisons": 3}
    result = rs.contrasts(f, cfg)
    for metric, expected in (("net", 2.0), ("adjusted", -1.0)):
        for tag in (
            "delta",
            "lo95",
            "hi95",
            "lo_family",
            "hi_family",
            "omit_week_min",
            "omit_week_max",
        ):
            assert result[metric + "_" + tag] == pytest.approx(expected)
    assert result["valid_draws"] == 1000
    assert rs.contrasts(f[f.arm], cfg) == {}
    assert "adjusted_lo95" not in rs.contrasts(f[~f.arm | f.week.eq(2)], cfg)

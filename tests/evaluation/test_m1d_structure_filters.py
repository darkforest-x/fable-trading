"""Temporal and price-boundary checks for prior area and closed imbalance tags."""

import numpy as np
import pandas as pd
import pytest

from yoyo.evaluation import m1d_structure_filters as m


def test_value_area_reached_exactly_and_ties_expand_up():
    assert m.area([3, 4, 3], 1) == (1, 2)
    assert m.area([4, 4, 2], 1) == (0, 1)
    assert m.area([7, 1, 2], 0) == (0, 0)
    assert m.area([2, 3, 5], 2) == (1, 2)


def test_value_edges_strict_rejection_with_sweep_low_inclusive():
    bars = np.tile([110, 180, 100, 105], (12, 1)) * m.S
    # All rows tie. Start at row 39 and expand upward before going down.
    x = m.rejected(bars, 124 * m.S, 181 * m.S, 120 * m.S)
    assert x["category"] == "both" and (x["val"], x["vah"]) == (124, 180)
    assert m.rejected(bars, 124 * m.S, 180 * m.S, 124 * m.S)["category"] == "none"
    assert m.rejected(bars, 125 * m.S, 181 * m.S, 124 * m.S)["category"] == "VAH"
    assert m.rejected(bars, 124 * m.S, 125 * m.S, 123 * m.S)["category"] == "VAL"


def test_closed_leg_only_and_deep_edge_inclusive():
    leg = np.repeat(
        [[112, 115, 110, 112], [112, 120, 98, 99], [99, 100, 96, 97]], 12, axis=0
    )
    deep = np.tile([99, 100, 95, 96], (3, 1))
    assert m.retest(leg, deep)["selected"]
    assert m.retest(leg[:-12], deep)["category"] == "no_gap"
    deep[:, 1] = 99
    assert m.retest(leg, deep)["category"] == "away"
    leg[-1, 1] = 110
    assert not m.retest(leg, deep)["gaps"]
    with pytest.raises(ValueError):
        m.retest(leg, deep[:2])


def test_joint_change_ignores_unmatched_and_keeps_correlated_rows():
    df = pd.DataFrame(
        {
            "week": [1, 1, 2, 2, 3],
            "net_r": [2, 0, 1, 0, 99],
            "control": [1, 0, 1, 0, np.nan],
            "excess": [1, 0, 0, 0, np.nan],
            "selected": [True, False, True, False, True],
        }
    )
    result = m.joint(df, {"seed": 2, "draws": 1000})
    assert result["net_r"]["delta"] == 0.75
    assert result["excess"]["delta"] == 0.25
    assert result["excess"]["ci"] == [0, 0.5]
    assert result["net_r"]["weeks"] == 2
    assert m.joint(df.assign(selected=False), {"seed": 2, "draws": 1000}) == {}

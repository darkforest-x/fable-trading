"""Synthetic invariants for static fractions of independent native M1-D exits."""

import numpy as np
import pandas as pd

from yoyo.research_workspace import m1d_va_split as m


def test_unused_leg_funding_and_single_entry_fee():
    monday = np.array([2.0, 0.08, 1.92, np.nan])
    poc = np.array([0.4, 0.04, 0.36, -0.01])
    assert m.mix(monday, poc, 100)[3] == -0.01
    assert np.isnan(m.mix(monday, poc, 0)[3])
    half = m.mix(monday, poc, 50)
    assert np.isnan(half[3])
    np.testing.assert_allclose(half[:3], [1.2, 0.06, 1.14])
    np.testing.assert_allclose(m.mix(monday, poc, 30)[:3], [1.52, 0.068, 1.452])


def test_one_vote_per_entry_and_common_funding_coverage():
    rows = pd.DataFrame(
        {
            "draw": [0, 1, 2, 0, 1, 0],
            "ref": list("aaabbc"),
            "week": "2026-01-05",
            "split": "OOS",
            "fund_r": [0.01] * 6,
            "new_fund_r": [0.01, 0.01, np.nan, 0.01, 0.01, 0.01],
        }
    )
    values = pd.DataFrame(
        {"net_r": [1.0, -1.0, 1.0, 2.0, 2.0, -3.0], "fund_r": 0.01, "stress_r": -0.2}
    )
    real = m.match(values, rows)
    assert len(real) == 3
    assert real.control.mean() == 1.0
    assert np.isnan(real.loc["a", "control_funded"])
    assert real.loc["b", "control_funded"] == 1.99
    assert np.isnan(real.loc["c", "control"])


def test_net_win_is_not_average_of_leg_win_rates():
    base = pd.DataFrame(
        {
            "net_r": [-1.0, 3.0, -1.0],
            "control": [0.2, 0.0, -0.1],
            "week": ["w1", "w1", "w2"],
            "gross_r": [-0.95, 3.05, -0.95],
            "fee_r": 0.05,
            "expiry_r": 0.0,
            "funded": np.nan,
            "control_funded": np.nan,
            "stress_r": 0.0,
            "control_stress": 0.0,
        }
    )
    split = base.copy()
    split["net_r"] = m.mix(base.net_r, pd.Series([0.8, 0.6, 1.2]), 50)
    split["gross_r"] = split.net_r + split.fee_r
    split["control"] += 0.1
    stats = m.describe(split, base)
    assert stats["wins"] == 2 and stats["nonwin_to_win"] == 1
    assert stats["at_least_2r"] == 0 and stats["original_2r_total"] == 1.8
    assert stats["funded_n"] == 0 and stats["funded"] is None
    assert np.isclose(stats["changes"]["adjusted_delta"]["mean"], 0.8 / 3 - 0.1)
    assert stats["changes"]["delta"]["valid"] == 10000

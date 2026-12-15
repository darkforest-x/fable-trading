"""Synthetic checks for the fixed M3 and M4 follow-up features."""

import numpy as np
import pandas as pd

from yoyo.research_workspace import rejection_followup as f


def test_volume_ratio_excludes_decision_and_uses_previous_24_hours():
    v = pd.Series(np.full(30, 10.0), index=np.arange(30) * f.r.H)
    v.iloc[25] = 5
    v.iloc[26] = 9999
    ratio = f.volume_ratio(v)
    assert np.isnan(ratio.iloc[24])
    assert ratio.iloc[26] == 0.5
    pd.testing.assert_series_equal(ratio.iloc[:27], f.volume_ratio(v.iloc[:27]))


def test_zero_baseline_is_missing():
    v = pd.Series([0.0] * 25 + [2.0, 3.0])
    assert np.isnan(f.volume_ratio(v).iloc[26])


def test_rebound_uses_only_second_close_and_confirmation_close():
    close = pd.Series([100.0, 999.0, 105.0, 1.0], index=[10, 11, 12, 13])
    got = f.rebound_return(close, [10, 99], [12, 12])
    assert np.isclose(got[0], 0.05)
    assert np.isnan(got[1])
    assert np.isclose(f.rebound_return(close.iloc[:3], [10], [12])[0], 0.05)


def test_m4_contrasts_equal_weight_episodes_and_match_within_episode():
    rows = []
    for t, values in [(1, [10, 20, 30]), (2, [50])]:
        for v in values:
            rows.append(
                {
                    "decision_ms": t,
                    "week": 1,
                    "segment": "early",
                    "group_followup": "positive",
                    "net_bp": v,
                    "gross_bp": v + 10,
                    "fee_bp": 10,
                    "paired_net_bp": v - 1,
                    "control_net_bp": 1,
                    "beats_btc": 1.0,
                }
            )
        rows.append(
            {
                "decision_ms": t,
                "week": 1,
                "segment": "early",
                "group_followup": "nonpositive",
                "net_bp": 0,
                "gross_bp": 10,
                "fee_bp": 10,
                "paired_net_bp": -1,
                "control_net_bp": 1,
                "beats_btc": 0.0,
            }
        )
    out = f.summarize_table("m4", pd.DataFrame(rows))["periods"]["all"]
    assert out["groups"]["positive"]["net_bp"] == 35
    assert out["contrasts_first_minus_second"]["net_bp"]["difference"] == 35
    assert out["groups"]["positive"]["beats_btc_fraction"] == 1


def test_missing_feature_and_unpaired_are_counted():
    data = pd.DataFrame(
        [
            {
                "decision_ms": 1,
                "week": 1,
                "segment": "early",
                "group_followup": "lower",
                "net_bp": 10,
                "gross_bp": 20,
                "fee_bp": 10,
                "paired_net_bp": np.nan,
                "control_net_bp": np.nan,
            },
            {
                "decision_ms": 2,
                "week": 1,
                "segment": "early",
                "group_followup": "missing",
                "net_bp": 5,
                "gross_bp": 15,
                "fee_bp": 10,
                "paired_net_bp": 4,
                "control_net_bp": 1,
            },
        ]
    )
    out = f.summarize_table("m3", data)["periods"]["all"]
    assert out["missing_feature"] == 1 and out["missing_controls"] == 1
    assert out["groups"]["lower"]["paired_signals"] == 0
    assert out["contrasts_first_minus_second"]["net_bp"] is None

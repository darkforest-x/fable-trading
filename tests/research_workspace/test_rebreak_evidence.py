"""Prefix, timestamp, assignment and accounting guards for the R2 study."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace import rebreak_evidence as ev

H = ev.H


def fixture():
    t = np.arange(40) * H
    o, h, l, c, v = [
        np.full(len(t), price, dtype=float) for price in (101, 102, 100.8, 101.5, 10)
    ]
    v[24:32] = 20
    v[32:35] = [12, 6, 12]
    v[35] = 30
    l[33] = 100.25
    o[35], h[35], l[35], c[35] = 101, 105, 100, 104
    row = SimpleNamespace(
        confirm_close_ms=36 * H, hold_h_pre=4, min_dist_atr=0, group_id="A"
    )
    line = SimpleNamespace(
        known_ms=20 * H,
        break_close_ms=32 * H,
        is_4h_break=True,
        break_atr=1.0,
        a_ms=0,
        b_ms=H,
        a_price=100.0,
        b_price=100.0,
    )
    return (
        row,
        line,
        (t, o, h, l, c, v),
        (np.arange(12 * len(t)) * ev.M, np.repeat(v / 12, 12)),
    )


def test_nonoverlapping_volume_windows_and_trigger_geometry():
    x = ev.candle_features(*fixture())
    assert x["break_volume"] == 2
    assert x["retest_volume"] == 0.3
    assert x["trigger_volume"] == 3
    assert x["body"] == 0.6 and x["close_location"] == 0.8
    assert x["displacement"] == 2 and x["retest_open"] == 33 * H


def test_trigger_only_retest_is_missing_and_does_not_move_the_reference():
    row, line, hourly, five = fixture()
    hourly[3][33] = 101
    x = ev.candle_features(row, line, hourly, five)
    assert np.isnan(x["retest_volume"])
    assert x["trigger_volume"] == 3 and x["running_high"] == 102
    assert x["retest_open"] == 35 * H


def test_future_mutation_cannot_change_features():
    row, line, hourly, five = fixture()
    before = ev.candle_features(row, line, hourly, five)
    for series in hourly[1:]:
        series[36:] = np.nan
    five[1][36 * 12 :] = np.nan
    assert ev.candle_features(row, line, hourly, five) == before


def test_volume_drift_and_gaps_cannot_pass():
    row, line, hourly, five = fixture()
    five[1][400] += 1
    with pytest.raises(ValueError, match="volume drift"):
        ev.candle_features(row, line, hourly, five)
    with pytest.raises(ValueError, match="constituents"):
        ev.candle_features(row, line, hourly, tuple(np.delete(x, 401) for x in five))
    with pytest.raises(ValueError, match="Missing breakout"):
        ev.candle_features(row, line, tuple(np.delete(x, 25) for x in hourly), five)


def test_incomplete_history_only_removes_affected_feature():
    row, line, hourly, five = fixture()
    x = ev.candle_features(row, line, tuple(np.delete(a, 4) for a in hourly), five)
    assert np.isnan(x["break_volume"])
    assert x["retest_volume"] == 0.3 and x["trigger_volume"] == 3


def test_freeze_primary_early_cut_and_preserve_unknown():
    x = pd.DataFrame(
        {
            "group_id": list("abcdef"),
            "symbol": "X",
            "confirm_close_ms": 36 * H,
            "split": ["IS", "IS", "IS", "IS", "OOS", "IS"],
            "has_support": [True, True, False, True, True, True],
            "excluded": ["", "", "", "gap", "", ""],
            "break_ms": 32 * H,
            "box_hours": 3,
            "body": [0.3, 0.5, 0.9, 0.9, 0.9, np.nan],
            "open": 0,
            "close": 0,
            "low": 0,
            "high": 0,
        }
    )
    tagged, cut = ev.classify(x, {"variable": "body", "cut": None, "operator": ">"})
    assert cut == 0.4 and tagged.arm.iloc[:5].tolist() == [
        False,
        True,
        True,
        True,
        True,
    ]
    assert pd.isna(tagged.arm.iloc[5])


def test_funding_comparison_holds_group_ids_fixed():
    f = pd.DataFrame(
        {
            "group_id": list("abcd"),
            "symbol": "X",
            "split": "OOS",
            "confirm_close_ms": 36 * H,
            "has_support": True,
            "excluded": "",
            "arm": [True, False] * 2,
        }
    )
    p = f.drop(columns=["excluded", "arm"]).assign(
        funding=False,
        slip_bp=0,
        week=[0, 0, 1, 1],
        signal_r=[1.0, 2.0, 3.0, 4.0],
        control_r=0.0,
        excess_r=[1.0, 2.0, 3.0, 4.0],
        reason=1,
        gross_r=1.0,
        control_gross=0.0,
        n_controls=1,
    )
    q = p.iloc[2:].assign(funding=True, signal_r=[2.0, 3.0], excess_r=[2.0, 3.0])
    full = ev.summarize(
        f, pd.concat([p, q]), {"seed": 5, "draws": 100, "comparisons": 8}
    )
    oos = full[(full.split == "OOS") & (full.cohort == "supported")].set_index("cost")
    assert oos.loc["fee", "test_net"] == 2
    assert oos.loc["fee_on_funded", "test_net"] == 3
    assert oos.loc["funding", "test_net"] == 2 and oos.loc["funding", "test_n"] == 1

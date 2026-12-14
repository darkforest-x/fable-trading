"""Synthetic tests for NY calendar, TPO formation and paired path labels."""

import json

import numpy as np
import pandas as pd
import pytest

from yoyo.evaluation import btc_weekly_tpo_magnet as m

CFG = json.loads(m.CONFIG.read_text())


def test_tpo_counts_once_per_block_including_boundaries_and_lower_tie():
    # First block spans [100,500]; remaining blocks stay on row boundaries.
    bars = np.array(
        [
            [100, 400, 100, 120],
            [120, 500, 120, 120],
            [200] * 4,
            [200] * 4,
            [300] * 4,
            [300] * 4,
        ]
    )
    lo, hi, counts, idx, price = m.profile(bars, 4, 2)
    assert (lo, hi, idx, price) == (100, 500, 1, 250)
    assert counts.tolist() == [1, 2, 2, 1]
    assert m.row_of(500, lo, hi, 4) == 3
    # Lowest row has most votes, center is 101.5 ticks.
    bars = np.array([[100, 112, 100, 110], [100] * 4])
    assert m.profile(bars, 4, 1)[-1] == 102


@pytest.mark.parametrize(
    "start,minutes", [("2024-03-04", 10020), ("2024-10-28", 10140)]
)
def test_ny_dst_and_lost_minute_invalidates_two_windows(start, minutes):
    a = pd.Timestamp(start, tz=CFG["timezone"])
    dates = pd.date_range(a - pd.DateOffset(weeks=1), periods=5, freq="W-MON")
    ts = (
        pd.date_range(dates[0], dates[-1], freq="min", inclusive="left").asi8 // 1000000
    )
    cfg = dict(
        CFG,
        start=str(a.tz_convert("UTC")),
        end=str(dates[-1].tz_convert("UTC")),
        split=str((dates[2] + pd.Timedelta(hours=1)).tz_convert("UTC")),
    )
    clean = list(m.calendar(ts, cfg))
    assert clean[0][4] - clean[0][3] == minutes
    assert [w[-1] for w in clean] == ["", "split", ""]
    broken = list(m.calendar(np.delete(ts, 10220), cfg))
    assert [w[-1] for w in broken] == ["observation_gap", "profile_gap+split", ""]


def test_controls_preserve_side_and_exact_mean_distance_and_exclude_peaks():
    counts = np.ones(80, int)
    counts[30:32] = 10
    steps = m.offsets(1600, 1305, 1000, 1800, counts, CFG, "2024-03-04")
    assert len(set(steps)) == len(steps) == 20
    assert np.array_equal(
        steps, m.offsets(1600, 1305, 1000, 1800, counts, CFG, "2024-03-04")
    )
    targets = np.r_[1305 + steps, 1305 - steps]
    assert set(counts[m.row_of(targets, 1000, 1800, 80)]) == {1}
    assert (targets < 1600).all() and (1600 - targets).mean() == 295
    assert max(steps) <= 59
    assert not len(m.offsets(1306, 1305, 1000, 1800, counts, CFG, "2024-03-04"))


def test_exact_path_bounds_gaps_symmetric_and_unresolved():
    h, l = np.array([101, 109, 114]), np.array([98, 90, 111])
    assert m.path(h, l, 100, 107) == {
        "hit_min": 1,
        "pre_mae_bp": 200,
        "upper_mae_bp": 1000,
    }
    assert m.path(200 - l, 200 - h, 100, 93) == m.path(h, l, 100, 107)
    assert m.path(h, l, 100, 110) == {
        "hit_min": -1,
        "pre_mae_bp": 1000,
        "upper_mae_bp": 1000,
    }
    assert m.path(h, l, 100, 100) == {
        "hit_min": 0,
        "pre_mae_bp": 0.0,
        "upper_mae_bp": 0.0,
    }
    assert [m.race(a, b) for a, b in [(0, -1), (-1, 3), (1, 1), (-1, -1)]] == [
        "poc",
        "opposite",
        "ambiguous",
        "neither",
    ]


def test_future_path_changes_labels_only_and_preserves_cohort():
    ts = (
        pd.date_range(
            "2022-01-03", "2022-01-17", freq="min", inclusive="left", tz=CFG["timezone"]
        ).asi8
        // 1000000
    )
    cfg = dict(CFG, start="2022-01-10T05:00Z", end="2022-01-17T05:00Z")
    bars = np.full((len(ts), 4), 1305)
    bars[0] = [1000, 1800, 1000, 1200]
    bars[10080:] = 1600
    old, c1, _ = m.build(ts, bars, cfg)
    bars[-1, 2] = 1000
    new, c2, _ = m.build(ts, bars, cfg)
    assert old.hit_min.item() == -1 and new.hit_min.item() == 10079
    assert new.poc.item() == old.poc.item() == 130.5
    pd.testing.assert_series_equal(c1.price, c2.price)


def test_weeks_are_units_not_control_draws():
    events = pd.DataFrame(
        [
            {
                "week": "2022-01-10",
                "side": 1,
                "mid_side": 1,
                "distance_bp": 100,
                "peak_ties": 1,
                "hit_min": 1,
                "opposite_min": -1,
                "race": "poc",
                "pre_mae_bp": 1,
                "upper_mae_bp": 2,
            },
            {
                "week": "2022-01-17",
                "side": -1,
                "mid_side": 1,
                "distance_bp": 120,
                "peak_ties": 2,
                "hit_min": -1,
                "opposite_min": -1,
                "race": "neither",
                "pre_mae_bp": 3,
                "upper_mae_bp": 3,
            },
        ]
    )
    controls = events.iloc[[0, 0, 1, 1, 1, 1]].copy()
    s = m.summarize(events, controls, CFG)
    assert s["local"]["actual"] == s["local"]["control"] == 0.5
    assert s["local_controls"]["hit_rate"] == 0.5
    assert s["first_resolved"]["n"] == 1
    assert s["first_unconditional"]["control"] == 0.25
    assert s["hit_vs_coin"]["control"] == 0.25
    assert s["local"]["groups"] == 1

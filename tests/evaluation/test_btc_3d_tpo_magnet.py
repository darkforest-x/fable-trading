"""Synthetic tests for fixed three-day NY windows and reused TPO path rules."""

import json

import numpy as np
import pandas as pd

from yoyo.evaluation import btc_3d_tpo_magnet as m

CFG = json.loads(m.CONFIG.read_text())


def _minute_timestamps(start, end, zone):
    return (
        pd.date_range(start, end, freq="min", inclusive="left", tz=zone).asi8
        // 1_000_000
    )


def test_calendar_uses_fixed_three_local_days_across_dst_and_year():
    zone = CFG["timezone"]
    start = pd.Timestamp("2024-03-04", tz=zone)
    end = pd.Timestamp("2024-03-19", tz=zone)
    ts = _minute_timestamps(start - pd.DateOffset(days=3), end, zone)
    cfg = dict(
        CFG,
        start=str(start.tz_convert("UTC")),
        split=str(pd.Timestamp("2024-03-10", tz=zone).tz_convert("UTC")),
        end=str(end.tz_convert("UTC")),
        anchor_local=str(start.tz_localize(None)),
    )

    windows = list(m.calendar(ts, cfg))

    assert [window[0] for window in windows] == [
        "2024-03-04",
        "2024-03-07",
        "2024-03-10",
        "2024-03-13",
        "2024-03-16",
    ]
    assert [window[4] - window[3] for window in windows] == [
        4320,
        4320,
        4260,
        4320,
        4320,
    ]
    assert [window[1] for window in windows] == [
        "early",
        "early",
        "late",
        "late",
        "late",
    ]
    assert all(not window[-1] for window in windows)


def test_missing_minute_excludes_its_observation_and_following_profile():
    zone = CFG["timezone"]
    start = pd.Timestamp("2024-03-04", tz=zone)
    end = pd.Timestamp("2024-03-19", tz=zone)
    ts = _minute_timestamps(start - pd.DateOffset(days=3), end, zone)
    cfg = dict(
        CFG,
        start=str(start.tz_convert("UTC")),
        split=str(pd.Timestamp("2024-03-10", tz=zone).tz_convert("UTC")),
        end=str(end.tz_convert("UTC")),
        anchor_local=str(start.tz_localize(None)),
    )
    missing = int(
        np.searchsorted(
            ts, pd.Timestamp("2024-03-08T12:00", tz=zone).value // 1_000_000
        )
    )

    windows = list(m.calendar(np.delete(ts, missing), cfg))

    assert windows[1][-1] == "observation_gap"
    assert windows[2][-1] == "profile_gap"


def test_future_path_changes_labels_but_not_profile_or_control_positions():
    zone = CFG["timezone"]
    start = pd.Timestamp("2022-01-10", tz=zone)
    end = start + pd.DateOffset(days=3)
    ts = _minute_timestamps(start - pd.DateOffset(days=3), end, zone)
    cfg = dict(
        CFG,
        start=str(start.tz_convert("UTC")),
        split=str(end.tz_convert("UTC")),
        end=str(end.tz_convert("UTC")),
        anchor_local=str(start.tz_localize(None)),
    )
    bars = np.full((len(ts), 4), 1200, dtype=np.int64)
    prior_start = 0
    block_prices = np.array(
        [1000] + [1000 + 10 * row + 5 for row in range(1, 79)] + [1800] + [1205] * 64
    )
    for block, price in enumerate(block_prices):
        bars[prior_start + block * 30 : prior_start + (block + 1) * 30] = price
    observation_start = 3 * 24 * 60
    bars[observation_start:] = 1500

    original, controls, excluded = m.build(ts, bars, cfg)
    bars[-1, 2] = int(original.poc.iloc[0] * 10)
    changed, changed_controls, changed_excluded = m.build(ts, bars, cfg)

    assert not excluded and not changed_excluded
    assert original.week.tolist() == changed.week.tolist() == ["2022-01-10"]
    assert original.poc.tolist() == changed.poc.tolist()
    assert original.hit_min.item() == -1
    assert changed.hit_min.item() == 4319
    assert len(controls) == len(changed_controls) == 40
    pd.testing.assert_series_equal(controls.price, changed_controls.price)
    assert original.control_pairs.item() == 20

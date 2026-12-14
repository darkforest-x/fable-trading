"""Synthetic tests for NY monthly boundaries and quarterly TPO summaries."""

import json

import numpy as np
import pandas as pd

from yoyo.evaluation import btc_month_tpo_magnet as m
from yoyo.evaluation import btc_weekly_tpo_magnet as weekly

CFG = json.loads(m.CONFIG.read_text())


def _minute_timestamps(start, end, zone):
    return (
        pd.date_range(start, end, freq="min", inclusive="left", tz=zone).asi8
        // 1_000_000
    )


def test_calendar_uses_full_ny_months_and_local_dst_lengths():
    zone = CFG["timezone"]
    start = pd.Timestamp("2024-02-01", tz=zone)
    end = pd.Timestamp("2024-06-01", tz=zone)
    split = pd.Timestamp("2024-04-01", tz=zone)
    ts = _minute_timestamps(start - pd.DateOffset(months=1), end, zone)
    cfg = dict(
        CFG,
        start=str(start.tz_convert("UTC")),
        split=str(split.tz_convert("UTC")),
        end=str(end.tz_convert("UTC")),
    )

    months = list(m.calendar(ts, cfg))

    assert [row[0] for row in months] == [
        "2024-02-01",
        "2024-03-01",
        "2024-04-01",
        "2024-05-01",
    ]
    assert [row[4] - row[3] for row in months] == [41760, 44580, 43200, 44640]
    assert [row[1] for row in months] == ["early", "early", "late", "late"]
    assert all(not row[-1] for row in months)


def test_split_and_missing_minute_exclude_month_and_following_profile():
    zone = CFG["timezone"]
    start = pd.Timestamp("2024-02-01", tz=zone)
    end = pd.Timestamp("2024-06-01", tz=zone)
    split = pd.Timestamp("2024-03-15", tz=zone)
    ts = _minute_timestamps(start - pd.DateOffset(months=1), end, zone)
    cfg = dict(
        CFG,
        start=str(start.tz_convert("UTC")),
        split=str(split.tz_convert("UTC")),
        end=str(end.tz_convert("UTC")),
    )

    split_months = list(m.calendar(ts, cfg))
    assert [row[-1] for row in split_months] == ["", "split", "", ""]

    missing_at = int(
        np.searchsorted(
            ts, pd.Timestamp("2024-03-08T12:00", tz=zone).value // 1_000_000
        )
    )
    broken_months = list(m.calendar(np.delete(ts, missing_at), cfg))
    assert [row[-1] for row in broken_months] == [
        "",
        "observation_gap+split",
        "profile_gap",
        "",
    ]


def test_quarter_proxy_groups_calendar_quarters_but_keeps_true_event_dates():
    months = [
        "2021-10-01",
        "2021-11-01",
        "2021-12-01",
        "2022-01-01",
        "2022-02-01",
        "2022-03-01",
    ]
    proxies = pd.to_datetime([m.quarter_proxy_date(value) for value in months])
    groups = (proxies - pd.Timestamp("2021-10-18")).days // 21
    assert groups.tolist() == [0, 0, 0, 1, 1, 1]

    cfg = dict(CFG, bootstrap={**CFG["bootstrap"], "draws": 100, "weeks": 3})
    outcomes = [1, 0, 1, 0, 0, 1]
    events = pd.DataFrame(
        [
            {
                "week": month,
                "side": 1,
                "mid_side": 1,
                "distance_bp": 100,
                "peak_ties": 1,
                "hit_min": 1 if outcome else -1,
                "opposite_min": -1,
                "race": "poc" if outcome else "neither",
                "pre_mae_bp": 1,
                "upper_mae_bp": 2,
            }
            for month, outcome in zip(months, outcomes)
        ]
    )
    controls = pd.DataFrame(
        [
            {
                "week": month,
                "hit_min": -1,
                "pre_mae_bp": 3,
                "upper_mae_bp": 3,
            }
            for month in months
        ]
    )

    summary = m.summarize(events, controls, cfg)

    assert events.week.tolist() == months
    assert summary["local"]["groups"] == 2
    assert summary["local"]["nonzero_groups"] == 2


def test_future_path_changes_month_labels_not_profile_or_controls():
    zone = CFG["timezone"]
    start = pd.Timestamp("2022-03-01", tz=zone)
    end = start + pd.DateOffset(months=1)
    ts = _minute_timestamps(start - pd.DateOffset(months=1), end, zone)
    cfg = dict(
        CFG,
        start=str(start.tz_convert("UTC")),
        split=str(end.tz_convert("UTC")),
        end=str(end.tz_convert("UTC")),
    )
    bars = np.tile(np.array([1500, 1500, 1500, 1500]), (len(ts), 1))
    profile_end = np.searchsorted(ts, start.tz_convert("UTC").value // 1_000_000)
    blocks = profile_end // cfg["minutes_per_block"]
    for block in range(blocks):
        left = block * cfg["minutes_per_block"]
        right = left + cfg["minutes_per_block"]
        if block == 0:
            low, high, opening = 1000, 1800, 1010
        else:
            row = 10 if block > blocks - 300 else (block - 1) % 80
            low, high, opening = 1000 + row * 10, 1009 + row * 10, 1002 + row * 10
        bars[left:right] = [opening, high, low, opening]
    bars[profile_end:] = 1600
    bars[profile_end:, 1] = 1600
    bars[profile_end:, 2] = 1600
    bars[profile_end:, 3] = 1600

    expected_poc = weekly.profile(
        bars[:profile_end], cfg["rows"], cfg["minutes_per_block"]
    )[-1]
    old, controls, excluded = m.build(ts, bars, cfg)
    bars[profile_end + 10] = [1600, 1600, expected_poc, 1550]
    changed, changed_controls, changed_excluded = m.build(ts, bars, cfg)

    assert not excluded and not changed_excluded
    assert old.week.tolist() == changed.week.tolist() == ["2022-03-01"]
    assert old.poc.item() == changed.poc.item() == expected_poc * cfg["tick"]
    assert old.hit_min.item() == -1 and changed.hit_min.item() == 10
    assert len(controls) == len(changed_controls) == 40
    pd.testing.assert_series_equal(controls.price, changed_controls.price)
    assert old.control_pairs.item() == 20

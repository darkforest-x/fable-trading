"""Synthetic causal tests for the frozen cloud-contact and panic-retest studies."""

import numpy as np
import pandas as pd

from yoyo.research_workspace import radar_cloud_panic as r
from yoyo.research_workspace import radar_cloud_panic_stats as stats


def bars(n):
    times = np.arange(n, dtype=np.int64) * r.H
    return pd.DataFrame(
        {
            "ts": times,
            "open": np.full(n, 10.0),
            "high": np.full(n, 12.0),
            "low": np.full(n, 11.0),
            "close": np.full(n, 11.5),
        },
        index=pd.Index(times + r.H, name="decision_ms"),
    )


def test_contacts_are_distinct_and_reset(monkeypatch):
    b = bars(212)
    b.loc[b.index[[201, 202, 204, 206, 209]], "low"] = 9
    b.loc[b.index[207], ["open", "close", "low"]] = [8, 7, 6]
    f = pd.DataFrame(
        {"fast": 10.0, "slow": 8.0, "expand": True, "ceiling": 10.0}, index=b.index
    )
    monkeypatch.setattr(r, "cloud_features", lambda _: f)
    events = r.contacts(b)
    assert [e["touch_count"] for e in events] == [1, 2, 3, 1]
    assert [e["group"] for e in events] == ["1", "2", "3+", "1"]
    assert events[0]["trend_start_ms"] == b.index[200]
    assert events[-1]["trend_start_ms"] == b.index[208]


def test_cloud_features_are_prefix_causal():
    b = bars(300)
    b["close"] = 10 + np.arange(len(b)) / 100
    b["open"] = b.close
    b["high"] = b.close + 0.1
    b["low"] = b.close - 0.1
    full = r.cloud_features(b)
    prefix = r.cloud_features(b.iloc[:253])
    pd.testing.assert_frame_equal(full.iloc[:253], prefix)


def test_panic_requires_breadth_new_low_and_confirmed_second():
    t = np.arange(70, dtype=np.int64) * r.H
    lows = np.full(70, 100.0)
    lows[30], lows[40] = 90, 80
    breadth = np.full(70, 0.6)
    assert r.pivot_lows(lows).tolist() == [30, 40]
    assert r.pivot_lows(lows[:42]).tolist() == [30]
    events = r.panic_episodes(t, lows, breadth)
    assert len(events) == 1
    assert events[0]["decision_ms"] == t[42]
    breadth[30] = 0.5
    assert not r.panic_episodes(t, lows, breadth)


def test_relative_low_and_sampling_are_independent_of_btc_relative_return():
    low = np.full((60, 3), 100.0)
    low[20] = [80, 80, 80]
    low[35] = [81, 80, 79]
    e = {"first_i": 20, "second_i": 35, "btc_change": -0.10}
    rows = r.relative_groups(e, low, ["A", "B", "C"])
    assert [x["group"] for x in rows] == ["higher", "not_higher", "not_higher"]
    assert rows[2]["relative_btc"] > 0  # Still not a higher low.
    assert rows[0]["market_percentile"] > rows[2]["market_percentile"]
    selected = r.select_groups(rows, np.random.default_rng(7), maximum=1)
    assert sum(x["selected"] for x in selected) == 2
    assert selected[1]["inclusion_probability"] == 0.5


def test_controls_match_clock_bucket_and_exclude_signals():
    t = np.arange(1000, dtype=np.int64) * r.H
    bucket = np.zeros(len(t), dtype=int)
    blocked = np.zeros(len(t), dtype=bool)
    blocked[500] = True
    blocked[350] = True
    ix = r.controls(t, bucket, 500, blocked, np.random.default_rng(4), 0, 1000 * r.H)
    assert len(set(ix)) == 2
    for i in ix:
        assert not blocked[i] and 25 < abs(i - 500) <= 720
        assert (t[i] // (6 * r.H)) % 4 == (t[500] // (6 * r.H)) % 4
        assert i + 25 < len(t)


def test_weekly_intervals_and_paired_contrast():
    a = pd.DataFrame(
        {
            "week": [1, 1, 2, 2],
            "group": ["1", "2", "1", "2"],
            "net": [0.0, 2.0, 1.0, 3.0],
        }
    )
    assert stats.contrast(a, "net", "2", "1")["difference"] == 2
    assert stats.interval(a, "net") is not None
    assert stats.contrast(a, "net", "3+", "1") is None

"""Regression checks for pooled M1 research, with no order or network access."""

import numpy as np

from yoyo.research_workspace.spike_goal import m1_four_feed as feed


def test_known_inputs():
    cfg = feed.config()
    assert len(cfg["extra"]) == len(set(cfg["extra"])) == 56
    assert cfg["risk"] == [1000, 2, 0.01, 0.75]
    assert cfg["dates"][-3:] == ["2025-12-01", "2026-06-01", "2026-12-01"]


def test_earliest_event_and_directions():
    rows = []
    for name in "ABCD":
        for t in (10, 5):
            rows.append(
                {
                    "event": name,
                    "model": "M1-" + name,
                    "arm": "V4.2",
                    "levels": [1, 2, 3],
                    "t": t,
                }
            )
    batch = {"period": "prior", "rows": [*rows, dict(rows[0], event="v3", arm="V3")]}
    picked = feed.signed_rows([batch], "prior")
    assert [v["event"] for v in picked] == list("ABCD")
    assert all(v["t"] == 5 for v in picked)


def test_ohlc_alone_is_not_the_ohlcv_hash():
    data = np.arange(36, dtype=float).reshape(6, 6)
    assert feed.digest(data[:, :5]) == feed.digest(data[:, :5].copy())
    assert feed.digest(data[:, :5]) != feed.digest(data)

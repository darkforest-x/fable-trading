"""Synthetic checks for census coverage and native-fill reuse."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace import radar_cloud_panic as r
from yoyo.research_workspace import radar_cloud_panic_census as c


def test_preserves_original_and_adds_only_unsampled():
    times = r.BEGIN + np.arange(1000, dtype=np.int64) * r.H
    frames = {"A": pd.DataFrame({"close": np.full(1000, 10.0)}, index=times)}
    events = pd.DataFrame(
        {
            "symbol": ["A", "A"],
            "selected": [True, False],
            "decision_ms": [times[300], times[500]],
            "segment": ["early", "early"],
        }
    )
    original = pd.DataFrame(
        [
            {
                "event_id": 0,
                "draw": 0,
                "source": "archive",
                "symbol": "A",
                "decision_ms": times[300],
            }
        ]
    )
    paths = c.add_paths(events, original, frames)
    assert paths[paths.event_id == 0].to_dict("records") == original.to_dict("records")
    assert paths[paths.event_id == 1].draw.tolist() == [0, 1, 2]
    assert not paths.duplicated(["event_id", "draw"]).any()
    pd.testing.assert_frame_equal(paths, c.add_paths(events, original, frames))


def test_native_reuse_verifies_overlaps_and_only_requests_missing():
    base = {
        "source": ["archive"],
        "symbol": ["A"],
        "decision_ms": [r.H],
        "entry_ms": [2 * r.H],
        "exit_ms": [26 * r.H],
        "entry_price": [10.0],
        "exit_price": [11.0],
        "gross_bp": [1000.0],
        "fee_bp": [10.5],
        "net_bp": [989.5],
    }
    a = pd.DataFrame(base)
    reused = c.reuse_fills(a, a.copy())
    assert len(reused) == 1
    bad = a.copy()
    bad.loc[0, "net_bp"] = 900
    with pytest.raises(ValueError, match="Inconsistent reused"):
        c.reuse_fills(a, bad)
    paths = pd.concat(
        [a[r.KEY], a[r.KEY].assign(decision_ms=2 * r.H)], ignore_index=True
    )
    assert c.missing_clocks(paths, reused).decision_ms.tolist() == [2 * r.H]

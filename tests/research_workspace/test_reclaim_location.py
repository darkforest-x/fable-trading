"""Causal time-grid and categorization tests for V3 M1-D follow-ups."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace import reclaim_location as r


def test_rail_does_not_use_rounded_sweep_percentage():
    w = pd.DataFrame(
        {"group": ["extension", "equal", "accepted", "fast"], "peak_pct": [62] * 4}
    )
    assert r.classify(w, "rail").tolist() == [True, True, False, False]


def test_atr_cut_includes_equality_and_preserves_missing():
    w = pd.DataFrame({"score": [-0.5, 0.99, 1.0, 2.0, np.nan]})
    a = r.classify(w, "atr")
    assert a.iloc[:4].tolist() == [False, False, True, True]
    assert pd.isna(a.iloc[-1])


def test_missing_subbar_drops_its_hour_and_partial_ends():
    t = np.delete(np.arange(50), 18) * r.STEP
    prices = tuple(t / r.STEP + i for i in [0, 2, -2, 1])
    ts, ohlc = r.hourly(t, prices)
    assert ts.tolist() == [0, 2 * r.H, 3 * r.H]
    assert [x[0] for x in ohlc] == [0, 13, -2, 12]
    with pytest.raises(ValueError):
        r.hourly(np.insert(t, 0, 0), prices)


def test_previous_atr_is_not_affected_by_confirming_range_or_later_prices():
    lib = r.displacement.library()
    ts = np.arange(20) * r.H
    ticks = tuple(np.full(20, p, dtype=float) for p in [100, 102, 98, 100])
    ticks[3][15] = 96
    times = np.array([16 * r.H])

    def score():
        return r.displacement.feature_at_close(
            ts, ticks, times, lib.compute_segmented_pine_atr
        )[2][0]

    assert score() == 1
    ticks[1][15] = 200
    ticks[2][15:] = 1
    ticks[3][16:] = 5
    assert score() == 1
    assert np.isnan(
        r.displacement.feature_at_close(
            np.delete(ts, 14),
            tuple(np.delete(a, 14) for a in ticks),
            times,
            lib.compute_segmented_pine_atr,
        )[2][0]
    )

"""Verify market independence and no silent loss of observations."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_transfer_data as d


def test_membership_is_the_whole_difference():
    cfg = d.config()
    original = d.m.prior("inputs")["periods"]["first"]["symbols"]
    assert not set(original) & set(cfg["symbols"])
    assert len(cfg["symbols"]) == 34 and len(original) == 26


def test_candle_binning_preserves_extremes_and_totals():
    raw = np.array(
        [
            [0, 10, 13, 8, 9, 1.2],
            [60000, 9, 16, 8, 11, 22.0],
            [120000, 11, 12, 6, 12, 1.1],
        ]
    )
    assert d.bin_bars(raw, 3)[0].tolist() == [0, 10, 16, 6, 12, 24.3]
    with pytest.raises(ValueError):
        d.bin_bars(raw, 2)

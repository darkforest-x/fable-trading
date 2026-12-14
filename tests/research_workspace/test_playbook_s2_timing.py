"""Temporal and concentration checks on fixtures only."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.playbook_s2_timing import (
    H,
    active_at,
    concentration,
    timing,
)


def test_three_candle_offset_refers_to_completion():
    assert [timing(x) for x in [-1, 0, 1, None]] == ["before", "on", "next", "none"]
    with pytest.raises(ValueError):
        timing(2)


def test_activity_requires_visible_monday_and_completed_hour():
    ts = np.r_[np.arange(25), 26, 27] * H
    high, low = np.full(len(ts), 102.0), np.full(len(ts), 100.0)
    clocks = np.array([23, 24, 25, 26, 27]) * H
    assert active_at(ts, high, low, clocks, np.array([0])).tolist() == [
        False,
        True,
        True,
        False,
        True,
    ]
    high[:24] = 100.1
    assert not active_at(ts, high, low, clocks, np.array([0])).any()


def test_weight_simultaneous_events_once():
    d = pd.DataFrame(
        {
            "week_key": list("aaab"),
            "side": [1, 1, -1, 1],
            "symbol": list("wxyz"),
            "confirm_close_ms": [1, 1, 1, 2],
            "net_r": [1, 1, -2, 2],
            "ctrl": [0, 0, 1, 2],
        }
    )
    values = concentration(d)
    assert values["pulses"] == 3 and values["pulse_net"] == pytest.approx(1 / 3)
    assert values["weekly_net"] == 1
    assert values["pulse_control"] == 1

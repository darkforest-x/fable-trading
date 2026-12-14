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


def test_native_visual_and_scoring_filters_can_differ(tmp_path):
    import json
    import shutil
    import subprocess

    from yoyo.research_workspace.playbook_s2_timing import swift_methods

    if not shutil.which("swiftc"):
        pytest.skip("Native audit requires Swift")
    src = tmp_path / "main.swift"
    src.write_text(swift_methods())
    exe = tmp_path / "audit"
    subprocess.run(["swiftc", src, "-o", exe], check=True)
    # Center bar sweeps the high. Only the final close completes this FVG.
    # Weak and large gaps can both score, only the second is drawable.
    cases = [
        [
            i,
            1,
            1,
            -1,
            110,
            100,
            0,
            100,
            102,
            99,
            101,
            3600,
            101,
            111,
            100,
            110,
            7200,
            108,
            109,
            low,
            107,
        ]
        for i, low in enumerate([102.01, 106])
    ]
    output = subprocess.check_output(
        [exe], input="".join(json.dumps(row) + "\n" for row in cases), text=True
    )
    assert output.splitlines() == ["0,1,0,1,-99", "1,1,0,1,1"]

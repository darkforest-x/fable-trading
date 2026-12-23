"""Causality and alignment checks for the six-state M1 attribution."""

import numpy as np

from yoyo.research_workspace.spike_goal import m1_six_inputs as si


def daily(prices):
    return [
        [str(si.LEFT + i * si.DAY), p, p + 1, p - 1, p, 0, 0, 0, "1"]
        for i, p in enumerate(prices)
    ]


def test_only_prior_completed_closes():
    rows = daily(np.arange(100, 400, dtype=float))
    day = si.LEFT + 260 * si.DAY
    start = si.labels(rows)
    assert start[day] == "strong_up"
    assert start[si.LEFT + 210 * si.DAY] == "unknown"
    rows[260][4] = 101
    changed = si.labels(rows)
    assert changed[day] == start[day]
    assert changed[day + si.DAY] == "pullback"


def test_six_states_and_calendar():
    t = si.LEFT + 260 * si.DAY
    prices = np.arange(500, 200, -1, dtype=float)
    assert si.labels(daily(prices))[t] == "strong_down"
    prices[259] = 450
    assert si.labels(daily(prices))[t] == "bounce"
    prices[:] = 245
    assert si.labels(daily(prices))[t] == "high_range"
    prices[259] = 240
    assert si.labels(daily(prices))[t] == "low_range"
    assert len(set(si.PHASES)) == 6


def test_locked_gates_and_exits():
    q = si.config()
    assert q["entries"] == {
        "A": "rejected_h4",
        "B": "rejected_h4",
        "C": "edge_top",
        "D": "top",
    }
    assert list(q["plan"].values()) == [[0.1, "stop", 1.0]] * 4
    for code, gate in q["entries"].items():
        k = si.b.RULES.index(gate)
        for each in range(128):
            vals = [bool(each & (1 << j)) for j in range(7)]
            room, edge, top, h4 = vals[:4]
            bits = [room, edge, False, False, top, False, False, h4, False, False]
            expected = (
                edge and h4
                if code in "AB"
                else room and edge and top
                if code == "C"
                else top
            )
            assert bool(si.b.gates(*np.asarray(bits), k)) == expected

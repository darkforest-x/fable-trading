"""Causality and parity tests for the one M5 ordering contrast."""

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1d_m5_hold as a


def sample():
    t = a.o.QUARTER * 2
    bars = np.array(
        [
            [t + i * a.o.FIVE, 9, h, 8, c]
            for i, h, c in [
                (-4, 20, 16),
                (-3, 10, 10),
                (-2, 10, 9.9),
                (-1, 11, 9),
                (0, 500, 300),
            ]
        ],
        dtype=float,
    )
    old = [0, 9] + [0] * 6 + [10, 11]
    return t, bars, old


def test_first_quarter_only():
    t, x, old = sample()
    expected = [10, 10, 11, 10, 9.9, 9, 10]
    assert a.subbars(t, x, old) == expected
    x[0, 1:] = x[-1, 1:] = np.nan
    assert a.subbars(t, x, old) == a.subbars(t, x[1:-1], old) == expected


@pytest.mark.parametrize(
    "which", ["gap", "close", "hi", "invalid", "wrongclock", "duplicate"]
)
def test_fail_closed_on_incomplete_or_disputed_inputs(which):
    t, x, old = sample()
    if which == "gap":
        x = np.delete(x, 2, axis=0)
    if which == "duplicate":
        x[2, 0] = x[1, 0]
    if which == "close":
        old[1] = 0
    if which == "hi":
        old[9] = 20
    if which == "invalid":
        x[1, 2] = np.nan
    if which == "wrongclock":
        t += 1
    with pytest.raises(ValueError):
        a.subbars(t, x, old)


@pytest.mark.parametrize(
    "v,ok",
    [
        ((10, 9, 9, 9, 10), True),
        ((9, 10, 9, 9, 10), True),
        ((9, 9, 9, 9, 10), False),
        ((11, 11, 10, 9, 10), False),
        ((10, 10, 9, 10, 10), False),
    ],
)
def test_exact_edge_and_strict_closes(v, ok):
    assert a.held(*v) == ok


def test_scope_is_fixed_and_no_calendar_overlap():
    cfg = a.config()
    group = a.existing()
    assert tuple(group) == a.w.NAMES
    assert (
        a.o.millis(cfg["dates_utc_exclusive"][-1]) == group["prior"][0][0]["window"][0]
    )
    for x, y in group.values():
        assert x[0]["window"] == y[0]["window"]
        assert set(y[0]["instruments"]) <= set(cfg["symbols"])
        assert set(x[0]["instruments"]).isdisjoint(y[0]["instruments"])


def test_vector_gate_inherits_the_original_liquidity_slice():
    paths = {
        "early": [10, 9, 11, 10, 9, 9, 10],
        "late": [9, 9, 10, 9, 9, 9, 10],
        "tie": [10, 10, 11, 9, 10, 9, 10],
        "none": [8, 9, 9, 8, 8, 8, 10],
    }
    prior = {
        "early": ["all60", "prior20"],
        "late": ["all60", "prior20"],
        "tie": ["all60"],
        "none": [],
    }
    _, labels, _ = a.masks(paths, prior)
    assert set(labels["early"]) == set(a.LABELS)
    assert labels["late"] == prior["late"] and labels["tie"] == prior["tie"]
    assert labels["none"] == []


def test_actual_late_funding_second_cannot_enter_on_the_hour():
    grid = np.asarray([0, 300000, 600000])
    times, amounts, rates = a.h.cash_marks(
        [[7000, 0.001]], grid, np.array([100, 200, 300])
    )
    assert times.tolist() == [7000]
    assert amounts.tolist() == [0.1] and rates.tolist() == [0, 0.0005, 0]

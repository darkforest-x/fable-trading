"""Focused checks for the retrospective R2 matching contract."""

import numpy as np
import pandas as pd

from yoyo.research_workspace.radar_r2_support import (
    CUT,
    HOUR,
    cost_r,
    support_witness,
    valid_candidate,
    volatility,
    weekly_ci,
)


def test_support_visibility_and_retirement():
    line = {
        "a_ms": 0,
        "b_ms": 10,
        "a_price": 1.0,
        "b_price": 2.0,
        "known_ms": 20,
        "retired_ms": 30,
    }
    assert support_witness([line], 19, 9, 20) is None
    assert support_witness([line], 20, 9, 20) == line
    assert support_witness([line], 30, 9, 20) == line
    assert support_witness([line], 31, 9, 20) is None


def test_matching_checks_actual_candidate_not_inherited_metadata():
    times = np.array([CUT - 100 * HOUR, CUT - 76 * HOUR, CUT - 70 * HOUR])
    blocks = np.array([0, 0, 0])
    bins = np.array([1, 1, 2])
    btc = np.array([True, True, True])
    blocked = np.zeros(3, bool)
    taken = np.zeros(3, bool)
    assert valid_candidate(1, 0, times, blocks, bins, btc, blocked, taken)
    assert not valid_candidate(2, 0, times, blocks, bins, btc, blocked, taken)
    btc[1] = False
    assert not valid_candidate(1, 0, times, blocks, bins, btc, blocked, taken)


def test_volatility_uses_only_completed_history_and_rejects_gap():
    times = np.arange(400) * 300_000
    close = np.exp(np.arange(400) * 0.001)
    before = volatility(close, times)
    close[350:] *= 20
    assert np.array_equal(before[:350], volatility(close, times)[:350])
    times[200:] += 300_000
    assert volatility(close, times)[290] == -1


def test_costs_apply_slippage_to_market_fills_and_funding():
    d = pd.DataFrame(
        {
            "risk": [1.0, 1.0],
            "entry": [100.0, 100.0],
            "reason": [4, 1],
            "net_r": [2.0, -1.0],
            "real_funding_cost_bp": [2.0, -1.0],
        }
    )
    assert np.allclose(cost_r(d, 10, True), [1.88, -1.19])


def test_weekly_bootstrap_is_joint_and_reproducible():
    d = pd.DataFrame(
        {
            "confirm_close_ms": np.arange(8) * 7 * 24 * HOUR,
            "has_support": [True, False] * 4,
            "value": [1.0, 0.0] * 4,
        }
    )
    assert weekly_ci(d, "value", 200, 42) == (1.0, 1.0)

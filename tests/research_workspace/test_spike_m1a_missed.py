"""Invariant checks for a two-clock native event attribution."""

from decimal import Decimal

import numpy as np
import pytest

from yoyo.research_workspace.spike_goal import m1a_missed as m


def event(t, stop=10, symbol="ETH"):
    return {
        "symbol": symbol,
        "origin": t,
        "week": "2026-04-13",
        "stop": stop,
        "mid": 12,
        "target": 13,
        "event": str(t),
        "t": t + 10 * m.HOUR,
    }


def test_same_sweep_not_just_same_week():
    h = [event(0)]
    q = [event(2 * m.QUARTER), event(m.HOUR), event(5 * m.HOUR, symbol="SOL")]
    m.partition(q, h, [event(m.HOUR)])
    assert [r["missed"] for r in q] == [False, True, True]
    assert [r["week_missed"] for r in q] == [False, False, True]
    assert [r["hour_c"] for r in q] == [False, True, False]
    assert not q[0]["hour_filled"]
    assert m.sweep(event(2 * m.QUARTER, stop=9)) != m.sweep(h[0])


def test_duplicate_sweep_rejected():
    with pytest.raises(AssertionError):
        m.partition([event(0), event(m.QUARTER)], [], [])


def test_comparison_before_rounding():
    assert not m.qualifies(100, 103)
    assert not m.qualifies(0.001, 0.00103)
    assert m.qualifies(0.001, Decimal(".00103001"))


def test_full_prefix_is_required():
    prices = np.array([[0, 10, 12, 9, 11], [m.QUARTER, 11, 12, 11, 12]])
    assert m.replay.valid(prices, 0, m.QUARTER * 2)
    assert not m.replay.valid(prices[:1], 0, m.QUARTER * 2)
    prices[1, 0] += m.QUARTER
    assert not m.replay.valid(prices, 0, m.QUARTER * 2)


def test_fees_and_half_leg_weights():
    leg = {
        "ambiguous": 0,
        "reason": 4,
        "exit_price": 102,
        "exit_time": m.FIVE,
        "fees": 0.0704,
        "friction": 0.05,
        "funding": 0.001,
        "gross": 2,
        "net": 1.8786,
        "key": "e/0",
    }
    second = dict(
        leg,
        key="e/1",
        reason=0,
        exit_price=100,
        gross=0,
        fees=0.1,
        friction=0.1,
        net=-0.201,
    )
    obs = m.economics(
        {
            "side": 1,
            "legs": [leg, second],
            "price": 100,
            "risk": 1,
            "time": 0,
            "i": 0,
            "end_i": 1,
            "net_r": 0.8388,
        }
    )
    assert (
        obs["net_pct"] == pytest.approx(0.8388)
        and obs["first_paid"]
        and not obs["final_paid"]
    )
    assert obs["legs_at_expiry"] == 1


def test_notional_summary_and_matched_delta():
    x = [
        {"week": "a", "net_pct": 2, "net_r": 1, "control": {"net_pct": 1, "net_r": 0.5}}
    ] * 2
    assert m.ci(x) == {
        "weeks": 1,
        "net_pct": [2, 2],
        "delta_pct": [1, 1],
        "delta_r": [0.5, 0.5],
    }

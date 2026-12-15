"""Synthetic guards for the fixed-entry exit comparison."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace import rebreak_exit as ex


def test_complete_window_is_independent_of_realized_exit():
    t = ex.CUT - 300 * ex.H
    m5 = np.arange(t, t + ex.HOLD + ex.M5, ex.M5)
    h1 = np.arange(t, t + ex.HOLD + ex.H, ex.H)
    assert ex.horizon_reason(t, m5, h1) == "complete"
    assert ex.horizon_reason(t, np.delete(m5, 10), h1) == "incomplete_5m"
    assert ex.horizon_reason(t, m5, np.delete(h1, 10)) == "incomplete_1h"
    assert ex.horizon_reason(ex.CUT - ex.H, m5, h1) == "crosses_period_end"


def test_any_missing_member_removes_group():
    rows = pd.DataFrame(
        {
            "group_id": ["a", "a", "b", "b", "c"],
            "role": ["signal", "control", "signal", "control", "signal"],
            "window_reason": [
                "complete",
                "incomplete_5m",
                "complete",
                "complete",
                "complete",
            ],
        }
    )
    assert ex.complete_groups(rows).tolist() == [False, False, True, True, False]


def test_identity_and_fee_reconciliation():
    a = pd.DataFrame(
        [
            {
                "trade_id": "a",
                "group_id": "g",
                "symbol": "X",
                "side": 1,
                "entry_ms": 0,
                "entry": 100.0,
                "stop": 99.0,
                "risk": 1.0,
            }
        ]
    )
    ex.verify_identity(a, a.copy())
    with pytest.raises(ValueError):
        ex.verify_identity(a, a.assign(stop=98.0))
    b = pd.DataFrame(
        [
            {
                "entry": 100.0,
                "risk": 1.0,
                "exit_price": 103.0,
                "reason": 4,
                "gross_r": 3.0,
                "fee_r": 0.0706,
                "net_r": 2.9294,
            }
        ]
    )
    ex.verify_fee(b, "tp3r")
    with pytest.raises(ValueError):
        ex.verify_fee(b, "cloud")


def test_slippage_market_only_and_funding():
    rows = pd.DataFrame(
        {
            "entry": [100.0, 100.0],
            "risk": [1.0, 1.0],
            "reason": [4, 1],
            "net_r": [2.0, -1.0],
            "real_funding_cost_bp": [2.0, -1.0],
        }
    )
    assert np.allclose(ex.cost_r(rows, 10, True, "tp3r"), [1.88, -1.19])
    assert np.allclose(ex.cost_r(rows, 10, False, "cloud"), [1.8, -1.2])


def test_continuation_never_assigns_same_bar_order():
    f = pd.DataFrame(
        {
            "reason_tp3r": [4, 4, 4, 4, 1],
            "exit_ms_tp3r": [10, 10, 10, 10, 10],
            "exit_ms_cloud": [20, 20, 10, 5, 20],
            "gross_r_tp3r": [3.0] * 5,
            "gross_r_cloud": [1.0, 4.0, 3.0, 1.0, -1.0],
        }
    )
    assert ex.continuation(f).tolist() == [
        "gave_back",
        "continued",
        "same_5m_bar",
        "no_3r_before_cloud",
        "no_3r_before_cloud",
    ]


def test_weekly_bootstrap_preserves_paired_differences():
    f = pd.DataFrame({"entry_ms": np.arange(5) * 7 * 24 * ex.H, "delta": [1.0] * 5})
    assert ex.weekly_interval(f, "delta", 100, 42) == (1.0, 1.0, 5)
    assert np.isnan(ex.weekly_interval(f.iloc[:1], "delta", 100, 42)[0])


def test_summary_equal_weights_controls_per_signal_and_common_funding():
    rows = []
    for gid, vals in [("a", [1.0, 2.0, 4.0]), ("b", [3.0, 0.0])]:
        for j, r in enumerate(vals):
            rows.append(
                {
                    "group_id": gid,
                    "role": "signal" if j == 0 else "control",
                    "symbol": "X",
                    "entry_ms": 0,
                    "split": "IS",
                    "entry": 100.0,
                    "risk": 1.0,
                    "reason_tp3r": 4,
                    "reason_cloud": 3,
                    "net_r_tp3r": r,
                    "net_r_cloud": r + 1,
                    "gross_r_tp3r": r,
                    "gross_r_cloud": r + 1,
                    "funding_covered_tp3r": gid == "a",
                    "funding_covered_cloud": True,
                    "real_funding_cost_bp_tp3r": 0.0,
                    "real_funding_cost_bp_cloud": 0.0,
                    "continuation": "continued",
                }
            )
    p, stats, _ = ex.summarize(pd.DataFrame(rows))
    base = stats[(stats.split == "IS") & (stats.slip_bp == 0) & ~stats.funding].iloc[0]
    funded = stats[(stats.split == "IS") & (stats.slip_bp == 0) & stats.funding].iloc[0]
    assert base.n == 2 and base.control_tp3r == 1.5
    assert funded.n == 1
    assert len(p[p.funding]) == 2

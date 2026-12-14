"""Synthetic schema and summary checks for the four-arm OTE statistics module."""

import numpy as np
import pandas as pd
import pytest

from yoyo.research_workspace.m1d_ote_stats import (
    attach_ledger,
    paired_bootstrap,
    summarize_frames,
    validate_inputs,
)


def fixture_frames(*, constant_arm_returns=False):
    events = [
        (1, "2024-01-01", "IS", False, ["filled"] * 4),
        (2, "2024-01-01", "IS", False, ["filled", "missed", "filled", "filled"]),
        (3, "2024-01-08", "IS", False, ["filled"] * 4),
        (4, "2024-01-15", "IS", False, ["missed"] * 4),
        (5, "2025-01-06", "OOS", False, ["filled"] * 4),
        (6, "2025-01-13", "OOS", True, ["filled"] * 4),
    ]
    outcomes = {
        1: [1.0, 0.0, 1.0, 2.0],
        2: [-1.0, 0.0, 0.0, 0.0],
        3: [1.0, -1.0, 2.0, -2.0],
        5: [0.5, 0.25, -0.5, 0.75],
        6: [-0.5, 0.5, 1.5, -1.5],
    }
    if constant_arm_returns:
        for event, *_ in events:
            outcomes[event] = [0.4, 0.2, 0.0, -0.2]
        events = [
            (event, week, split, review, ["filled"] * 4)
            for event, week, split, review, _ in events
        ]

    opportunities = []
    ledger = []
    for event, week, split, review, statuses in events:
        for arm_index, arm in enumerate("ABCD"):
            status = statuses[arm_index]
            opportunities.append(
                dict(
                    event=event,
                    symbol=f"S{event}",
                    week_key=week,
                    split=split,
                    arm=arm,
                    status=status,
                    review=review,
                )
            )
            if status != "filled":
                continue
            net = outcomes[event][arm_index]
            expiry = 0.1 if event == 1 and arm == "A" else 0.0
            fund = -0.02 if event == 1 and arm == "A" else np.nan
            ambiguous = event == 3 and arm == "D"
            ledger.append(
                dict(
                    event=event,
                    arm=arm,
                    draw=0,
                    gross_r=net + 0.01,
                    fee_r=0.01,
                    net_r=net,
                    slip10_r=0.05,
                    fund_r=fund,
                    ambiguous=ambiguous,
                    expiry_r=expiry,
                    mid_reason=0 if expiry else 1,
                    opp_reason=1,
                )
            )
            # Event 2/A intentionally has no control so unmatched fills are visible.
            if event == 2 and arm == "A":
                continue
            control_net = net - 0.2
            ledger.append(
                dict(
                    event=event,
                    arm=arm,
                    draw=1,
                    gross_r=control_net + 0.01,
                    fee_r=0.01,
                    net_r=control_net,
                    slip10_r=0.05,
                    fund_r=np.nan,
                    ambiguous=False,
                    expiry_r=0.0,
                    mid_reason=1,
                    opp_reason=1,
                )
            )
            if event == 1 and arm == "A":
                second_net = net - 0.4
                ledger.append(
                    dict(
                        event=event,
                        arm=arm,
                        draw=2,
                        gross_r=second_net + 0.01,
                        fee_r=0.01,
                        net_r=second_net,
                        slip10_r=0.05,
                        fund_r=np.nan,
                        ambiguous=False,
                        expiry_r=0.0,
                        mid_reason=1,
                        opp_reason=1,
                    )
                )
    return pd.DataFrame(opportunities), pd.DataFrame(ledger)


def test_summary_uses_opportunities_as_denominator_and_reports_observations_separately():
    opportunities, ledger = fixture_frames()
    summary, paired = summarize_frames(opportunities, ledger, draws=500, seed=17)
    a = summary.query("review == False and split == 'IS' and arm == 'A'").iloc[0]
    assert a.n == 4 and a.fills == 3 and a.unfilled == 1
    assert a.fill_rate == pytest.approx(0.75)
    assert a.total_net_r == pytest.approx(1.0)
    assert a.net_per_opportunity_r == pytest.approx(0.25)
    assert a.win_rate == pytest.approx(2 / 3)
    assert a.control_mean_r == pytest.approx(0.75)
    assert a.paired_excess_mean_r == pytest.approx(0.25)
    assert a.unmatched_fills == 1
    assert a.expiry_contribution_total_r == pytest.approx(0.1)
    assert a.expiry_legs_n == 1
    assert a.funding_coverage == pytest.approx(1 / 3)
    assert a.fund_mean_r == pytest.approx(-0.02)
    assert summary.review_scope.eq("main").sum() == 12
    assert summary.review_scope.eq("observation").sum() == 12
    assert set(paired.review) == {False}
    assert len(paired.query("comparison == 'arm_difference'")) == 18
    assert len(paired.query("comparison == 'control_excess'")) == 12


def test_joint_week_bootstrap_keeps_constant_paired_arm_differences_exact():
    opportunities, ledger = fixture_frames(constant_arm_returns=True)
    attached = attach_ledger(opportunities, ledger)
    paired = paired_bootstrap(attached, seed=29, draws=1000)
    row = paired.query(
        "split == 'IS' and comparison == 'arm_difference' and arm_a == 'A' and arm_b == 'B'"
    ).iloc[0]
    assert row.estimate_r == pytest.approx(0.2)
    assert row.ci95_low == pytest.approx(0.2)
    assert row.ci95_high == pytest.approx(0.2)
    assert row.familywise and row.family_size == 6


def test_validation_requires_four_arms_and_exact_draw_zero_reconciliation():
    opportunities, ledger = fixture_frames()
    with pytest.raises(ValueError, match="exactly one opportunity"):
        validate_inputs(opportunities.iloc[:-1], ledger)
    with pytest.raises(ValueError, match="draw-0 execution"):
        validate_inputs(
            opportunities,
            ledger[~((ledger.event == 1) & (ledger.arm == "A") & (ledger.draw == 0))],
        )


def test_control_draws_average_per_fill_and_do_not_create_unfilled_outcomes():
    opportunities, ledger = fixture_frames()
    attached = attach_ledger(opportunities, ledger)
    a = attached.query("event == 1 and arm == 'A'").iloc[0]
    assert a.control_draws == 2
    assert a.control_mean_r == pytest.approx(0.7)
    assert a.paired_excess_r == pytest.approx(0.3)
    missed = attached.query("event == 4 and arm == 'A'").iloc[0]
    assert missed.actual_net_r == 0
    assert pd.isna(missed.control_mean_r)
    assert pd.isna(missed.paired_excess_r)


def test_expiry_inference_uses_nonzero_contribution_without_leg_reasons():
    opportunities, ledger = fixture_frames()
    ledger = ledger.drop(columns=["mid_reason", "opp_reason"])
    summary, _ = summarize_frames(opportunities, ledger, draws=20)
    row = summary.query("review == False and split == 'IS' and arm == 'A'").iloc[0]
    assert row.expiry_legs_n == 1

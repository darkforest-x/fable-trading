"""Reconciliation guards for existing native fills."""

import pandas as pd
import pytest

from yoyo.research_workspace import radar_ledger_checks as audit


def test_fixed_horizon_prevents_exit_conditioning():
    cut = audit.r2.CUT
    h = audit.H
    ts = pd.Series([cut - 240 * h, cut - h, cut, audit.r2.END - 239 * h])
    assert audit.within(ts).tolist() == [True, False, True, False]


def test_moving_clock_or_fee_fails():
    f = pd.DataFrame(
        [
            {
                "entry_price": 100.0,
                "exit_price": 105.0,
                "decision_ms": 0,
                "entry_ms": audit.H,
                "exit_ms": 25 * audit.H,
                "fee_bp": 10.25,
                "net_bp": 489.75,
            }
        ]
    )
    assert audit.verify_timed(f) == 0
    for bad in [f.assign(entry_ms=0), f.assign(fee_bp=10.0)]:
        with pytest.raises(ValueError):
            audit.verify_timed(bad)

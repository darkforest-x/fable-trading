"""Admission clocks and denominators for the V2.31 MSB contrast."""
from importlib.util import find_spec

import numpy as np
import pandas as pd
import pytest

from yoyo.evaluation.range_msb5 import (
    anchors, entries_for, fresh_breaks, ledger, summarize, wait_for_break,
)


@pytest.mark.parametrize("side", [1, -1])
def test_new_swing_only_strict_break_and_prefix_invariance(side):
    closes = np.array([8, 10, 11, 9, 11, 8, 10, 12]) * side
    pivots = np.array([10, np.nan, np.nan, np.nan, np.nan, 11, np.nan, np.nan]) * side
    full = fresh_breaks(closes, pivots, side)
    assert np.flatnonzero(full[0]).tolist() == [2, 7]
    for end in range(1, len(closes)):
        for truncated, expected in zip(fresh_breaks(closes[:end], pivots[:end], side), full):
            np.testing.assert_array_equal(truncated, expected[:end])


@pytest.mark.parametrize("side", [1, -1])
def test_no_backdating_stop_priority_and_deadline(side):
    allowed = np.ones(10, bool)
    lows, highs = np.full(10, 99), np.full(10, 101)
    breaks = np.zeros(10, bool)
    breaks[[0, 6, 7]] = True
    stop = 100 - 2*side
    args = (0, side, stop, lows, highs, allowed, breaks)
    assert wait_for_break(*args, 6) == ("confirmed", 6)
    assert wait_for_break(*args, 5) == ("timeout", -1)
    (lows if side > 0 else highs)[6] = stop
    assert wait_for_break(*args, 6) == ("invalid", -1)
    allowed[4] = False
    assert wait_for_break(*args, 6) == ("session", -1)
    assert wait_for_break(8, *args[1:], 6) == ("censored", -1)


def test_controls_are_later_or_unmatched():
    ix = pd.date_range("2026-01-06 06:05", periods=90, freq="5min", tz="UTC")
    f = pd.DataFrame(dict(open=100., high=101., low=99., close=100.), index=ix)
    real = pd.DataFrame([dict(pair_id=i, week=pd.Timestamp("2026-01-05", tz="UTC").value,
                              segment=0, bucket=1, entry_i=i, entry=100., side=1,
                              stop=99., end_i=89, key="low", touch_i=i//3)
                         for i in [44, 86]])
    source = dict(midpoint="2026-02-01T00:00Z", volatility_edges=[.01])
    out = anchors(f, real, dict(seed_offset=0, symbol="BTC", tick=.1), source,
                  dict(controls=5, seed=1), np.ones(len(f), bool))
    draws = out[out.replicate > 0]
    assert draws.anchor_i.nunique() == 5 and (draws.anchor_i > 44).all()
    assert out.iloc[-1].controls == 0


@pytest.mark.skipif(not find_spec("nautilus_trader"), reason="isolated Nautilus test")
def test_actual_2_2_pivot_ignores_wick_and_enters_at_later_close():
    ix = pd.date_range("2026-01-06 06:05", periods=10, freq="5min", tz="UTC")
    f = pd.DataFrame(dict(open=100., high=[101, 102, 105, 104, 103, 107, 106, 108, 104, 103],
                          low=99., close=[100, 101, 102, 103, 102, 105, 106, 101, 102, 101]), index=ix)
    raw = pd.DataFrame([dict(anchor_i=4, symbol="BTC", side=1, stop=98.)])
    opp, orders = entries_for(f, raw, np.ones(len(f), bool), 6)
    assert opp.loc[0, "pivot_confirm_i"] == 4
    assert orders.entry_i.tolist() == [4, 6] and orders.risk.tolist() == [4, 8]
    assert orders.stop.tolist() == [98., 98.]


def test_skips_zero_only_for_opportunities_and_control_weights():
    opp = pd.DataFrame(dict(symbol="BTC", pair_id=[1, 2, 1, 2, 2], replicate=[0, 0, 1, 1, 2],
                            controls=[1, 2, 1, 2, 2], week=1, anchor_i=1, trigger_i=2, side=1,
                            status=["confirmed", "timeout", "confirmed", "timeout", "timeout"],
                            delay_min=5.))
    trades = pd.DataFrame([dict(arm=arm, anchor=i, gross_r=v+.1, net_r=v, fee_r=.1,
                                net_notional_bp=v*10, risk=1., entry=100., exit_i=4, reason=7)
                           for arm, vals in [("base", [1, -1, 2, -1, -1]), ("msb", [2, None, 1])]
                           for i, v in enumerate(vals) if v is not None])
    out = summarize(ledger(opp, trades), dict(seed=1, draws=20))
    assert out["delta"]["trade_R"][0] == 2.
    assert out["delta"]["opportunity_R"][0] == 1.
    assert out["timing_on_confirmed"]["trade_R"][0] == 1.
    assert out["random"]["base"]["trade_R"] == .5
    assert out["random"]["msb"]["opportunity_R"] == .5


def test_peer_week_bootstrap_reports_distinct_control_support():
    opp = pd.DataFrame(dict(symbol="BTC", pair_id=[1, 2, 1], replicate=[0, 0, 1],
                            controls=[1, 0, 1], week=123, anchor_i=[1, 1, 4],
                            trigger_i=[2, 2, 6], side=1, status="confirmed", delay_min=5.))
    trades = pd.DataFrame([dict(arm=a, anchor=i, gross_r=1., net_r=.9, fee_r=.1,
                                net_notional_bp=90, risk=1., entry=100., exit_i=10,
                                reason=0 if a == "msb" and i == 1 else 7)
                           for a in ("base", "msb") for i in range(3)])
    out = summarize(ledger(opp, trades), dict(seed=1, draws=20))
    assert out["matched_anchors"] == 1
    assert out["matched"]["base"]["weighted_trades"] == 1
    assert out["actual"]["msb"]["trade_R_ci95"] == pytest.approx([.9, .9])
    assert out["execution"]["msb"]["unique_time_side"] == 1
    assert out["execution"]["msb"]["terminal_R"] == pytest.approx(.9)

"""Mirrored band, clock, and actual-fee integration tests for the MSB pullback."""
from importlib.util import find_spec

import pandas as pd
import pytest

from yoyo.evaluation.range_msb5_fib import plan_orders, replay, verify

CFG = dict(band_per_mille=[618, 750], wait_minutes=30, maker=.0002, taker=.0005)
ZONE = "America/New_York"


def candles(start="2026-01-06 00:05"):
    ix = pd.date_range(start, periods=18, freq="5min", tz=ZONE).tz_convert("UTC")
    return pd.DataFrame(dict(open=101., high=102., low=99., close=101.), index=ix)


def trigger(side=1, stop=98.):
    return pd.DataFrame(dict(status=["timeout", "confirmed"], symbol="TEST", anchor_i=0,
                             trigger_i=[-1, 2], side=side, stop=stop))


@pytest.mark.parametrize("side", [1, -1])
def test_inward_tick_and_frozen_trigger_extreme(side):
    bars = candles()
    bars.iloc[2] = [100., 102., 98., 100.]
    opp = trigger(side, 100-2*side)
    before = plan_orders(bars, opp, .1, ZONE, CFG)
    bars.iloc[3:] = [100., 150., 50., 110.]
    pd.testing.assert_frame_equal(plan_orders(bars, opp, .1, ZONE, CFG), before)
    assert before.anchor.tolist() == [1]
    row = before.iloc[0]
    assert (row.entry_i, row.expire_i, row.decision) == (2, 8, "submit")
    assert row.entry == pytest.approx(100-.5*side)
    assert row.deep_price == pytest.approx(100-side)
    assert row.risk == pytest.approx(1.5)


def test_no_market_conversion_no_out_of_band_rounding():
    bars = candles()
    bars.iloc[2] = [100., 102., 99., 99.5]
    assert plan_orders(bars, trigger(), .1, ZONE, CFG).decision.item() == "not_resting"
    assert plan_orders(bars, trigger(stop=101.), 1., ZONE, CFG).decision.item() == "empty_band"


def test_session_deadline_and_partial_sample_boundary():
    bars = candles("2026-01-09 23:40")
    assert plan_orders(bars, trigger(), .1, ZONE, CFG).expire_i.item() == 3
    bars = candles("2026-01-09 23:45")
    assert plan_orders(bars, trigger(), .1, ZONE, CFG).decision.item() == "session"
    with pytest.raises(ValueError, match="Incomplete"):
        plan_orders(candles().iloc[:8], trigger(), .1, ZONE, CFG)


@pytest.mark.skipif(not find_spec("nautilus_trader"), reason="isolated Nautilus test")
@pytest.mark.parametrize("stopped", [False, True])
def test_limit_then_confirmed_pivot_or_entry_bar_stop_actual_fees(stopped):
    bars = candles()
    quarters = [[100, 102, 99, 100], [100, 106, 97 if stopped else 99, 105],
                [105, 110, 104, 108], [108, 109, 103, 105], [105, 107, 102, 104],
                [104, 106, 101, 103]]
    for k, q in enumerate(quarters):
        bars.iloc[3*k:3*k+2] = q[0]
        bars.iloc[3*k+2] = q
    plans = plan_orders(bars, trigger(), .1, ZONE, CFG)
    trades, fills, audit = replay(bars, plans, dict(symbol="TEST", tick=.1), CFG)
    verify(bars, plans, pd.DataFrame(audit["opportunities"]), trades, fills, .1, CFG)
    row = trades.iloc[0]
    assert row.entry_i == 5 and row.entry == 99.5
    assert (row.exit_i, row.exit_price, row.reason) == ((5, 98., 1) if stopped else (14, 104., 7))
    assert row.fee_r == pytest.approx((99.5*.0002+row.exit_price*.0005)/1.5)


def test_misses_count_only_in_opportunity_denominator_and_controls_are_paired():
    from yoyo.evaluation.range_msb5_fib import combine, summarize

    opp = pd.DataFrame(dict(symbol="TEST", pair_id=[1, 2, 3, 1, 2, 2], side=1,
                            status=["confirmed", "confirmed", "timeout"] + ["confirmed"]*3,
                            trigger_i=[1, 2, -1, 3, 4, 5], controls=[1, 2, 0, 1, 2, 2],
                            replicate=[0, 0, 0, 1, 1, 2], week=1))

    def trade(i, arm, value):
        return dict(anchor=i, arm=arm, entry_i=i+5, exit_i=i+6, entry=100., risk=1.,
                    reason=7, net_r=value, gross_r=value+.1, fee_r=.1, net_notional_bp=value*100.)

    previous = pd.DataFrame([trade(i, "base", 1.) for i in opp.index] +
                            [trade(i, "msb", -1.) for i in (0, 1, 3, 4, 5)])
    plans = pd.DataFrame(dict(anchor=[0, 1, 3, 4, 5], trade_id=list("abcde"), decision="submit"))
    outcomes = pd.DataFrame(dict(trade_id=list("abcde"),
                                 status=["filled", "expired", "filled", "filled", "expired"]))
    trades = pd.DataFrame([trade(0, "fib", 3.), trade(3, "fib", 2.), trade(4, "fib", -1.)])
    out = summarize(combine(opp, previous, plans, outcomes, trades), dict(seed=1, draws=30))
    assert out["actual"]["fib"]["trade_R"] == 3.
    assert out["actual"]["fib"]["opportunity_R"] == 1.
    assert out["actual"]["fib"]["confirmation_R"] == 1.5
    assert out["delta"]["trade_R"] == [4.]*3
    assert out["random"]["fib"]["trade_R"] == 1.
    assert out["random"]["fib"]["opportunity_R"] == .75
    assert out["net_of_random_delta"]["trade_R"] == [2.]*3

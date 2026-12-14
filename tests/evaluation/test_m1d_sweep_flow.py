"""Synthetic clock, swing confirmation, missing-data, and causality checks."""

import numpy as np
import pandas as pd

from yoyo.evaluation import m1d_sweep_flow as m


def parent_bars(sweep_peak=130, latest_pivot=125, green_sweep=False):
    sweep_ms = 22 * m.H
    ts = np.arange(0, sweep_ms + m.H, m.STEP, dtype=np.int64)
    bars = np.tile(np.array([100, 110, 90, 100], dtype=np.int64) * m.S, (len(ts), 1))
    for hour, high in ((5, 120), (18, latest_pivot)):
        rows = (ts >= hour * m.H) & (ts < (hour + 1) * m.H)
        bars[rows, 1] = high * m.S
    rows = (ts >= sweep_ms) & (ts < sweep_ms + m.H)
    bars[rows, 0] = 101 * m.S
    bars[rows, 1] = sweep_peak * m.S
    bars[rows, 2] = 95 * m.S
    bars[rows, 3] = (101 if green_sweep else 99) * m.S
    return ts, bars, sweep_ms


def flow_bars(end_ms, buy=3, close=99):
    index = np.arange(0, end_ms, m.Q, dtype=np.int64)
    result = pd.DataFrame(
        {
            "volume": np.full(len(index), 10.0),
            "taker_buy_volume": np.full(len(index), float(buy)),
            "close": np.full(len(index), 100.0),
        },
        index=index,
    )
    if len(result):
        result.iloc[-1, result.columns.get_loc("close")] = close
    return result


def test_divergence_uses_latest_confirmed_lower_pivot_and_negative_cvd():
    ts, bars, sweep = parent_bars()
    result = m.divergence_tag(ts, bars, flow_bars(sweep + m.H), sweep)
    assert result["selected"]
    assert result["category"] == "negative_cvd"
    assert result["pivot_ms"] == 18 * m.H
    assert result["pivot_high"] == 125
    assert result["window_start_ms"] == 19 * m.H
    assert result["window_end_ms"] == sweep + m.H


def test_newest_pivot_at_or_above_sweep_peak_does_not_fall_back():
    ts, bars, sweep = parent_bars(sweep_peak=123, latest_pivot=125)
    result = m.divergence_tag(ts, bars, flow_bars(sweep + m.H), sweep)
    assert result["selected"] is None
    assert result["category"] == "no_higher_high"
    assert result["pivot_ms"] == 18 * m.H
    assert result["pivot_high"] == 125


def test_divergence_requires_complete_5m_and_15m_windows():
    ts, bars, sweep = parent_bars()
    missing_5m = np.flatnonzero(ts == 10 * m.H + m.STEP)[0]
    result = m.divergence_tag(
        np.delete(ts, missing_5m),
        np.delete(bars, missing_5m, axis=0),
        flow_bars(sweep + m.H),
        sweep,
    )
    assert result["selected"] is None
    assert result["category"] == "missing_5m_hour"
    assert result["missing_5m_bars"] == 1

    quarter = flow_bars(sweep + m.H).drop(index=20 * m.H)
    result = m.divergence_tag(ts, bars, quarter, sweep)
    assert result["selected"] is None
    assert result["category"] == "missing_flow_quarters"


def test_absorption_proxy_requires_positive_net_buy_and_a_red_hour():
    ts, bars, sweep = parent_bars()
    result = m.absorption_tag(ts, bars, flow_bars(sweep + m.H, buy=8), sweep)
    assert result["selected"]
    assert result["category"] == "net_buy_red_hour"
    assert result["net_taker_delta"] == 24
    assert result["taker_buy_share"] == 0.8

    ts, green, sweep = parent_bars(green_sweep=True)
    result = m.absorption_tag(
        ts, green, flow_bars(sweep + m.H, buy=8, close=101), sweep
    )
    assert not result["selected"]
    assert result["category"] == "net_buy_nonred_hour"

    result = m.absorption_tag(ts, bars, flow_bars(sweep + m.H, buy=5), sweep)
    assert not result["selected"]
    assert result["category"] == "nonbuy_red_hour"


def test_absorption_requires_all_five_minute_and_quarter_bars():
    ts, bars, sweep = parent_bars()
    missing_5m = np.flatnonzero(ts == sweep + 2 * m.STEP)[0]
    result = m.absorption_tag(
        np.delete(ts, missing_5m),
        np.delete(bars, missing_5m, axis=0),
        flow_bars(sweep + m.H),
        sweep,
    )
    assert result["selected"] is None
    assert result["category"] == "missing_5m_hour"

    quarters = flow_bars(sweep + m.H).drop(index=sweep + m.Q)
    result = m.absorption_tag(ts, bars, quarters, sweep)
    assert result["selected"] is None
    assert result["category"] == "missing_flow_quarters"


def test_bars_after_sweep_hour_do_not_change_either_tag():
    ts, bars, sweep = parent_bars()
    flow = flow_bars(sweep + m.H)
    divergence = m.divergence_tag(ts, bars, flow, sweep)
    absorption = m.absorption_tag(ts, bars, flow, sweep)

    future_ts = np.arange(sweep + m.H, sweep + 2 * m.H, m.STEP, dtype=np.int64)
    future = np.tile(
        np.array([100, 1000, 1, 999], dtype=np.int64) * m.S, (len(future_ts), 1)
    )
    future_flow = pd.DataFrame(
        {"volume": 1e9, "taker_buy_volume": 0.0, "close": -999.0},
        index=np.arange(sweep + m.H, sweep + 2 * m.H, m.Q, dtype=np.int64),
    )
    later_flow = pd.concat([flow, future_flow])
    assert (
        m.divergence_tag(
            np.r_[ts, future_ts], np.vstack([bars, future]), later_flow, sweep
        )
        == divergence
    )
    assert (
        m.absorption_tag(
            np.r_[ts, future_ts], np.vstack([bars, future]), later_flow, sweep
        )
        == absorption
    )


def test_sweep_hour_must_be_closed_at_msb_to_be_observable():
    assert m._unavailable_at_msb() == {
        "selected": None,
        "category": "sweep_hour_not_closed_by_msb",
    }

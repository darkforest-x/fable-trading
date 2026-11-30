"""Unit tests verifying all critical data cleaning, indicator, V1.9 break detection,
funding settlement, strict margin enforcement, and boundary-hour MTM fixes.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SHARED = Path(__file__).resolve().parents[1] / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
sys.path.insert(0, str(SHARED))

import lib_trendline as lt

from yoyo.monitor import trendline_break_rules as rules


def test_strip_trailing_zombie_bars_preserves_intermediate_maintenance() -> None:
    ts = np.arange(0, 6 * lt.M5_MS, lt.M5_MS, dtype=np.int64)
    o = np.array([10.0, 10.0, 11.0, 12.0, 12.0, 12.0])
    h = np.array([10.5, 10.0, 11.5, 12.5, 12.0, 12.0])
    l = np.array([9.5, 10.0, 10.5, 11.5, 12.0, 12.0])
    c = np.array([10.0, 10.0, 11.0, 12.0, 12.0, 12.0])
    v = np.array([100.0, 0.0, 50.0, 80.0, 0.0, 0.0])

    ts2, _o2, h2, l2, _c2, v2, stripped = lt.strip_trailing_zombie_bars(ts, o, h, l, c, v)
    assert stripped == 2
    assert len(ts2) == 4
    # Index 1 intermediate zero-volume maintenance bar MUST remain intact
    assert v2[1] == 0.0 and h2[1] == l2[1] == 10.0


def test_leading_and_long_suspension_zombie_cleaning_preserves_short_maintenance() -> None:
    # 5 leading pre-listing zombies + 10 active + 19 short maintenance + 10 active + 300 suspension + 10 active
    n_lead, n_a1, n_maint, n_a2, n_susp, n_a3 = 5, 10, 19, 10, 300, 10
    tot = n_lead + n_a1 + n_maint + n_a2 + n_susp + n_a3
    ts = np.arange(tot, dtype=np.int64) * lt.M5_MS
    c = np.full(tot, 10.0, dtype=float)
    o = c.copy()
    h = c + 0.5
    l = c - 0.5
    v = np.full(tot, 100.0, dtype=float)

    # Leading zombies
    h[:n_lead] = l[:n_lead] = c[:n_lead] = o[:n_lead] = 1.0
    v[:n_lead] = 0.0
    # Short 19-bar maintenance pause (95m < 24h -> MUST be preserved!)
    s_m = n_lead + n_a1
    h[s_m: s_m + n_maint] = l[s_m: s_m + n_maint] = c[s_m: s_m + n_maint] = o[s_m: s_m + n_maint] = 10.0
    v[s_m: s_m + n_maint] = 0.0
    # 300-bar delisting suspension (>= 288 -> MUST be dropped!)
    s_s = s_m + n_maint + n_a2
    h[s_s: s_s + n_susp] = l[s_s: s_s + n_susp] = c[s_s: s_s + n_susp] = o[s_s: s_s + n_susp] = 10.0
    v[s_s: s_s + n_susp] = 0.0

    ts, o, h, l, c, v, lead_n = lt.strip_leading_zombie_bars(ts, o, h, l, c, v)
    assert lead_n == n_lead
    ts, o, h, l, c, v, susp_n = lt.drop_long_suspension_zombie_runs(ts, o, h, l, c, v, min_run_bars=288)
    assert susp_n == n_susp
    assert len(ts) == n_a1 + n_maint + n_a2 + n_a3
    # Short exchange maintenance pause remains intact
    assert int(np.sum((v == 0.0) & (h == l))) == n_maint
    # Dropping the 300-bar suspension leaves a genuine internal gap so indicators reset
    gaps = lt.find_internal_gaps(ts, lt.M5_MS)
    assert len(gaps) == 1 and gaps[0]["missing_bars"] == n_susp


def test_clean_1h_zombie_bars_strips_delisted_tail_and_suspension_run() -> None:
    # 2 leading flat + 10 active + 1 single flat (keep) + 10 active + 40 constant suspension (drop) + 10 active + 50 trailing flat (drop)
    n = 2 + 10 + 1 + 10 + 40 + 10 + 50
    ts = np.arange(n, dtype=np.int64) * lt.H1_MS
    o = np.full(n, 5.0)
    h = np.full(n, 5.5)
    l = np.full(n, 4.5)
    c = np.full(n, 5.0)
    # Leading 2
    h[:2] = l[:2] = 5.0
    # Single flat bar at index 12 (kept)
    h[12] = l[12] = 5.0
    # Internal 40h suspension [23:63] (dropped)
    o[23:63] = h[23:63] = l[23:63] = c[23:63] = 2.0
    # Post-relist jump + trailing 50h delisted tail [73:] (dropped)
    o[63:] = h[63:] = l[63:] = c[63:] = 9.0
    h[63:73] = 9.8
    l[63:73] = 8.2

    ts2, _o2, h2, l2, _c2, n_lead, n_tail, n_susp = lt.clean_1h_zombie_bars(ts, o, h, l, c, min_suspension_bars=24)
    assert n_lead == 2 and n_tail == 50 and n_susp == 40
    assert len(ts2) == 10 + 1 + 10 + 10
    assert h2[-1] > l2[-1]
    gaps = lt.find_internal_gaps(ts2, lt.H1_MS)
    assert len(gaps) == 1 and gaps[0]["missing_bars"] == 40


def test_segmented_ema_and_atr_reset_strictly_across_gaps() -> None:
    # Two 1H segments separated by a 2-day gap
    seg1 = np.arange(0, 5 * lt.H1_MS, lt.H1_MS, dtype=np.int64)
    seg2 = np.arange(100 * lt.H1_MS, 105 * lt.H1_MS, lt.H1_MS, dtype=np.int64)
    ts = np.r_[seg1, seg2]
    close = np.array([100.0, 101.0, 102.0, 103.0, 104.0, 50.0, 51.0, 52.0, 53.0, 54.0])
    ema = lt.compute_segmented_ema(ts, close, lt.H1_MS, span=20)
    # First bar of second segment MUST reset exactly to close[5] = 50.0 (no bleed from 104.0!)
    assert ema[5] == pytest.approx(50.0)
    assert ema[0] == pytest.approx(100.0)

    # Pine ATR(3) must be NaN for first 2 bars of EACH segment
    high = close + 2.0
    low = close - 2.0
    atr = lt.compute_segmented_pine_atr(ts, high, low, close, lt.H1_MS, length=3)
    assert np.isnan(atr[0]) and np.isnan(atr[1]) and np.isfinite(atr[2])
    assert np.isnan(atr[5]) and np.isnan(atr[6]) and np.isfinite(atr[7])
    assert atr[7] == pytest.approx(4.0)


def test_is_4h_confirmed_break_rejects_replacement_and_single_bar() -> None:
    ts4 = np.arange(0, 10 * lt.H4_MS, lt.H4_MS, dtype=np.int64)
    c4 = np.array([90, 91, 92, 93, 94, 95, 105, 106, 107, 108], dtype=float)
    atr4 = np.full(10, 2.0)
    idx4_by_close = {int(ts4[i]) + lt.H4_MS: i for i in range(10)}

    a = rules._Pivot(0, int(ts4[0]), 100.0, 2.0)
    b = rules._Pivot(2, int(ts4[2]), 100.0, 2.0)

    # Case 1: Retired after 2 consecutive closes > 100 + 0.15*2 = 100.3 (bars 6 & 7) -> True
    ln_ok = rules._Line(a, b, born_ms=int(ts4[3]), known_ms=int(ts4[4]), retired_ms=int(ts4[7]) + lt.H4_MS, touch_until_ms=None)
    ok, bar_i = lt.is_4h_confirmed_break(ln_ok, ts4, c4, atr4, idx4_by_close)
    assert ok is True and bar_i == 7

    # Case 2: Retired on bar 6 (only 1 bar above line -> replacement retirement!) -> False
    ln_single = rules._Line(a, b, born_ms=int(ts4[3]), known_ms=int(ts4[4]), retired_ms=int(ts4[6]) + lt.H4_MS, touch_until_ms=None)
    ok2, bar_i2 = lt.is_4h_confirmed_break(ln_single, ts4, c4, atr4, idx4_by_close)
    assert ok2 is False and bar_i2 is None

    # Case 3: Aged out (touch_until_ms is not None) -> False
    ln_aged = rules._Line(a, b, born_ms=int(ts4[3]), known_ms=int(ts4[4]), retired_ms=int(ts4[7]) + lt.H4_MS, touch_until_ms=int(ts4[9]))
    ok3, _ = lt.is_4h_confirmed_break(ln_aged, ts4, c4, atr4, idx4_by_close)
    assert ok3 is False

    # Case 4: Extrapolated downward line <= 0 -> False (no divide-by-zero / negative level bug)
    a_steep = rules._Pivot(0, int(ts4[0]), 100.0, 2.0)
    b_steep = rules._Pivot(2, int(ts4[2]), 10.0, 2.0)
    ln_neg = rules._Line(a_steep, b_steep, born_ms=int(ts4[3]), known_ms=int(ts4[4]), retired_ms=int(ts4[7]) + lt.H4_MS, touch_until_ms=None)
    assert ln_neg.level_at_time(int(ts4[7])) < 0.0
    ok4, _ = lt.is_4h_confirmed_break(ln_neg, ts4, c4, atr4, idx4_by_close)
    assert ok4 is False


def test_confirm_close_stop_and_strict_margin_enforcement() -> None:
    # Unified confirm_close stop geometry
    res_l = lt.compute_confirm_close_stop(1, 100.0, 97.0, tick=0.01, dec=2)
    assert res_l is not None
    entry, stop, risk = res_l
    assert entry == 100.0 and stop == 97.0 and risk == pytest.approx(3.0)

    # Cap extreme wide stop at 6.5%
    res_wide = lt.compute_confirm_close_stop(-1, 100.0, 120.0, tick=0.01, dec=2)
    assert res_wide is not None
    assert res_wide[1] == pytest.approx(106.5)

    # Strict sum(margin) <= equity vs legacy uncapped margin
    # 6 simultaneous trades, each notional=0.75x equity, leverage=3x -> margin=0.25x equity each!
    # Strict mode can only open 4 concurrent positions (4 * 0.25 = 1.0x equity); legacy opens all 6 (1.5x equity)!
    t0 = lt.IS_START_MS
    trades = pd.DataFrame([
        {
            "trade_id": f"t{k}",
            "symbol": f"COIN{k}USDT",
            "scenario": "L3",
            "side": 1,
            "confirm_close_ms": t0,
            "entry_ms": t0,
            "exit_ms": t0 + 10 * lt.H1_MS,
            "hold_h": 10.0,
            "entry": 100.0,
            "stop": 99.0,  # 1% risk -> 1.5% risk_pct would request 1.5x notional -> capped at 0.75x -> margin 0.25x
            "risk": 1.0,
            "exit_price": 102.0,
            "net_notional_bp": 200.0,
            "net_r": 2.0,
            "reason": 3,
        }
        for k in range(6)
    ])
    s_strict, _ = lt.sim_portfolio(trades, mode="risk", slots=6, long_risk_pct=0.015, max_slot_notional_x=0.75, leverage=3.0, enforce_margin_cap=True)
    s_legacy, _ = lt.sim_portfolio(trades, mode="risk", slots=6, long_risk_pct=0.015, max_slot_notional_x=0.75, leverage=3.0, enforce_margin_cap=False)
    assert s_strict["taken"] == 4 and s_strict["skip_margin"] == 2
    assert s_strict["max_margin_util_pct"] <= 100.01
    assert s_legacy["taken"] == 6 and s_legacy["max_margin_util_pct"] == pytest.approx(150.0, abs=0.2)


def test_hourly_mtm_dd_captures_within_hour_crash_and_opening_cost() -> None:
    # A trade opens at t0 (12:00) and closes at t0 + 30min (within <= 1 hour!) at a profit,
    # AFTER dipping down to its stop-adjacent low intrabar, PLUS opening taker fee.
    t0 = lt.IS_START_MS
    tdf = pd.DataFrame([{
        "trade_id": "t1",
        "symbol": "TESTUSDT",
        "side": 1,
        "entry_ms": t0,
        "exit_ms": t0 + 30 * 60 * 1000,
        "entry": 100.0,
        "stop": 90.0,
        "notional": 2000.0,  # 2x equity -> 10% drop = -200U = -20% DD!
        "margin": 1000.0,
        "entry_cost_u": 10.0,  # 50bp opening cost -> -1% at entry hour!
        "fund_u_total": 0.0,
        "pnl_u": 50.0,  # ends profitably!
    }])
    px_lookup = {
        "TESTUSDT": (
            np.array([t0, t0 + lt.H1_MS], dtype=np.int64),
            np.array([99.0, 91.0], dtype=float),   # intrabar dip to 91 -> -9% * 2000 = -180U - 10U cost = -190U (-19% DD!)
            np.array([101.0, 105.0], dtype=float),
            np.array([100.0, 103.0], dtype=float),
        )
    }
    mtm = lt.compute_hourly_mtm_dd(tdf, px_lookup, init_eq=1000.0)
    # Must NOT be 0.0% (legacy code skipped trades <= 1h and ignored opening cost!)
    assert mtm["mtm_close_dd_pct"] >= 1.0  # opening cost at t0
    assert mtm["mtm_worst_dd_pct"] >= 18.9  # intrabar adverse dip in closing hour


def test_real_funding_settlement_sign_and_missing_month_guard() -> None:
    t0 = int(pd.Timestamp("2024-05-01T00:00:00Z").timestamp() * 1000)
    times = np.array([t0, t0 + 8 * lt.H1_MS, t0 + 16 * lt.H1_MS], dtype=np.int64)
    # Negative funding rate (-0.5% = -50bp per 8h): shorts PAY +50bp, longs RECEIVE -50bp!
    rates = np.array([-0.005, -0.005, -0.005], dtype=float)
    covered = {"2024-05"}

    # Short held from t0 to t0 + 16h experiences 2 settlements (t0+8h and t0+16h) -> pays +100bp
    cov_s, cost_s, n_s = lt.compute_trade_real_funding_bp(t0, t0 + 16 * lt.H1_MS, -1, times, rates, covered)
    assert cov_s is True and n_s == 2 and cost_s == pytest.approx(100.0)

    # Long receives 100bp -> cost = -100bp
    cov_l, cost_l, n_l = lt.compute_trade_real_funding_bp(t0, t0 + 16 * lt.H1_MS, 1, times, rates, covered)
    assert cov_l is True and n_l == 2 and cost_l == pytest.approx(-100.0)

    # Trade crossing into uncovered month 2024-06 MUST return covered=False (never treat missing as 0!)
    t_june = int(pd.Timestamp("2024-06-01T08:00:00Z").timestamp() * 1000)
    cov_m, cost_m, _ = lt.compute_trade_real_funding_bp(t0, t_june, -1, times, rates, covered)
    assert cov_m is False and np.isnan(cost_m)


def test_paired_cluster_bootstrap_widens_ci_under_burst_clustering() -> None:
    # 10 days total: 1 burst day with 50 identical winners (+1.0R), 9 quiet days with 2 mild losers (-0.2R) each.
    # Total trade mean is strongly positive (+0.68R), so naive i.i.d. looks p~0,
    # whereas day-clustered bootstrap MUST show wide CI crossing 0 and equal-day mean < 0!
    sig_rows = []
    ctrl_rows = []
    base = lt.OOS_START_MS
    gid = 0
    for day in range(10):
        t_day = base + day * 24 * lt.H1_MS
        n_trades = 50 if day == 0 else 2
        diff = 1.0 if day == 0 else -0.2
        for _ in range(n_trades):
            gid += 1
            sig_rows.append({"group_id": f"g{gid}", "confirm_close_ms": t_day, "net_r": diff})
            ctrl_rows.append({"group_id": f"g{gid}", "confirm_close_ms": t_day, "net_r": 0.0})
    sig_df = pd.DataFrame(sig_rows)
    ctrl_df = pd.DataFrame(ctrl_rows)

    res = lt.paired_cluster_bootstrap_diff_ci(sig_df, ctrl_df, cluster="day", n_boot=2000, seed=42)
    assert res["n_clusters"] == 10
    assert float(res["paired_mean"]) > 0.6
    assert float(res["equal_cluster_mean"]) < 0.0
    assert float(res["ci95_lo"]) < 0.0
    assert float(res["p_one_sided"]) > 0.15


def test_compute_5m_mtm_dd_stops_adverse_excursion_after_midhour_exit() -> None:
    # Trade enters at t0 (12:00) and exits profitably at t0 + 15m (12:15).
    # At 12:45 (AFTER exit!), price crashes to 90. 5m MTM must NOT charge post-exit crash!
    t0 = lt.IS_START_MS
    cm5 = t0 + np.arange(0, 13, dtype=np.int64) * lt.M5_MS
    lo5 = np.full(13, 99.5)
    hi5 = np.full(13, 101.0)
    cl5 = np.full(13, 100.5)
    lo5[9] = 90.0  # 12:45 crash AFTER trade closed at 12:15 (index 3)
    cl5[9] = 91.0

    tdf = pd.DataFrame([{
        "trade_id": "t_mid",
        "symbol": "TESTUSDT",
        "side": 1,
        "entry_ms": t0,
        "exit_ms": t0 + 3 * lt.M5_MS,
        "entry": 100.0,
        "stop": 90.0,
        "notional": 2000.0,
        "margin": 1000.0,
        "entry_cost_u": 1.0,
        "fund_u_total": 0.0,
        "pnl_u": 20.0,
    }])
    m5 = lt.compute_5m_mtm_dd(tdf, {"TESTUSDT": (cm5, lo5, hi5, cl5)}, init_eq=1000.0)
    assert m5["mtm5m_worst_dd_pct"] < 2.0

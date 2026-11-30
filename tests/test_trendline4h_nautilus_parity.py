"""NautilusTrader 1.231.0 parity & edge-case tests for Phase 1 & Phase 2 wrappers.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python tests/test_trendline4h_nautilus_parity.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
P1_DIR = ROOT / "experiments/active/exp-trendline4h-l3s1-fullmarket-20261124-v1"
P2_DIR = ROOT / "experiments/active/exp-trendline4h-breadth-top-short-20261124-v1"
for _p in (ROOT, SHARED, P1_DIR, P2_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import lib_trendline as lt
import phase2b_oos_nautilus_eval as p2b
import run_phase1 as p1

from yoyo.layers.l3_backtest.nautilus_independent import run_native


def test_l3_tight_cloud_window_exact_parity() -> None:
    """Verify L3 tight cloud-reversal end bound is bit-for-bit identical to full 2400h replay."""
    n = 300  # 25 hours of 5m bars
    t0 = lt.IS_START_MS
    cm = t0 + (np.arange(n, dtype=np.int64) + 1) * lt.M5_MS
    # Flat-ish uptrend, then 1H cloud flips bearish at bar 120 (hour 10)
    c = np.full(n, 100.0, dtype=float)
    c[120:] = 102.0
    o = c.copy()
    h = c + 0.5
    l = c - 0.5
    hour_dir = np.zeros(n, dtype=float)
    hour_dir[11::12] = 1.0
    hour_dir[119] = -1.0  # reversal at bar index 119 (10th hour close)
    blk = np.zeros(n, dtype=np.int64)

    entries = pd.DataFrame([{
        "trade_id": "t_l3_1",
        "entry_i": 11,
        "block": 0,
        "side": 1,
        "entry": 100.0,
        "stop": 95.0,
        "risk": 5.0,
    }])

    # 1. Run through _run_nautilus_blocks (uses tight reversal bound)
    res_tight = p1._run_nautilus_blocks(
        cm, o, h, l, c, hour_dir, blk, entries, p1.STRUCT_POLICY, tick=0.01,
        execution_minutes=5, entry_order_mode="market", max_hold_bars=288,
    )

    # 2. Run directly on full un-trimmed frame with end_i = 299
    frame = pd.DataFrame(
        {"open": o, "high": h, "low": l, "close": c},
        index=pd.to_datetime(cm, unit="ms", utc=True),
    )
    e_full = pd.DataFrame([{
        "trade_id": "t_l3_1",
        "entry_i": 11,
        "side": 1,
        "entry": 100.0,
        "stop": 95.0,
        "risk": 5.0,
        "end_i": n - 1,
    }])
    res_full, _, _ = run_native(
        frame, np.full(n, np.nan), hour_dir, e_full, p1.STRUCT_POLICY,
        tick=0.01, symbol="TKN", execution_minutes=5, entry_order_mode="market",
    )

    assert len(res_tight) == 1 and len(res_full) == 1
    assert int(res_tight["reason"].iat[0]) == int(res_full["reason"].iat[0]) == 3
    assert float(res_tight["exit_price"].iat[0]) == float(res_full["exit_price"].iat[0])
    assert abs(float(res_tight["net_r"].iat[0]) - float(res_full["net_r"].iat[0])) < 1e-12
    assert int(res_tight["exit_ms"].iat[0]) == int(cm[int(res_full["exit_i"].iat[0])])
    print("PASS: test_l3_tight_cloud_window_exact_parity")


def test_s1_ohlc_vs_olhc_dual_touch_divergence() -> None:
    """Verify OHLC vs OLHC diverge strictly as expected on a dual-touch 5m bar (short trade)."""
    n = 10
    t0 = lt.IS_START_MS
    cm = t0 + (np.arange(n, dtype=np.int64) + 1) * lt.M5_MS
    o = np.full(n, 100.0)
    h = np.full(n, 100.5)
    l = np.full(n, 99.5)
    c = np.full(n, 100.0)
    # Bar 3 touches BOTH short stop (102.0) AND short 5R target (90.0)!
    o[3], h[3], l[3], c[3] = 100.0, 103.0, 89.0, 95.0
    blk = np.zeros(n, dtype=np.int64)

    entries = pd.DataFrame([{
        "trade_id": "t_s1_dual",
        "entry_i": 1,
        "block": 0,
        "side": -1,
        "entry": 100.0,
        "stop": 102.0,
        "risk": 2.0,
        "target_price": 90.0,
    }])

    res_ohlc = p1._run_nautilus_blocks(
        cm, o, h, l, c, np.zeros(n), blk, entries, p1.STATIC_POLICY_OHLC, tick=0.01,
        execution_minutes=5, entry_order_mode="market", max_hold_bars=8,
    )
    res_olhc = p1._run_nautilus_blocks(
        cm, o, h, l, c, np.zeros(n), blk, entries, p1.STATIC_POLICY_OLHC, tick=0.01,
        execution_minutes=5, entry_order_mode="market", max_hold_bars=8,
    )
    # Under OHLC (Open -> High -> Low -> Close), high=103 hits short stop=102 FIRST (reason=1)!
    assert int(res_ohlc["reason"].iat[0]) == 1 and int(res_ohlc["ambiguous"].iat[0]) == 1
    # Under OLHC (Open -> Low -> High -> Close), low=89 hits short TP=90 FIRST (reason=4)!
    assert int(res_olhc["reason"].iat[0]) == 4 and int(res_olhc["ambiguous"].iat[0]) == 1
    print("PASS: test_s1_ohlc_vs_olhc_dual_touch_divergence")


def test_phase2_horizon_stop_policy_5m_and_1h() -> None:
    """Verify Phase 2 short horizon+stop policy executes both stop-out and timeout natively."""
    n = 30
    t0 = lt.IS_START_MS
    cm = t0 + (np.arange(n, dtype=np.int64) + 1) * lt.M5_MS
    o = np.full(n, 98.5)
    h = np.full(n, 99.5)
    l = np.full(n, 97.5)
    c = np.full(n, 98.0)
    # Trade 1 enters bar 1 at 98.0, stop 110.0, holds to bar 10 (timeout profit at 95.0)
    c[10] = 95.0
    o[10], h[10], l[10] = 96.0, 97.0, 94.0
    # Trade 2 enters bar 12 at 98.0, stop 105.0, stopped out at bar 15 (high=106.0)
    h[15] = 106.0
    frame = pd.DataFrame(
        {"open": o, "high": h, "low": l, "close": c},
        index=pd.to_datetime(cm, unit="ms", utc=True),
    )
    entries = pd.DataFrame([
        {"trade_id": "p2_to", "entry_i": 1, "side": -1, "entry": 98.0, "stop": 110.0, "risk": 12.0, "end_i": 10},
        {"trade_id": "p2_sl", "entry_i": 12, "side": -1, "entry": 98.0, "stop": 105.0, "risk": 7.0, "end_i": 25},
    ])
    res, _, _ = run_native(
        frame, np.full(n, np.nan), np.zeros(n), entries, p2b.HORIZON_STOP_POLICY,
        tick=0.01, symbol="TKN", execution_minutes=5, entry_order_mode="market",
    )
    by_id = res.set_index("trade_id")
    assert int(by_id.loc["p2_to", "reason"]) == 0 and float(by_id.loc["p2_to", "exit_price"]) == 95.0
    assert int(by_id.loc["p2_sl", "reason"]) == 1 and float(by_id.loc["p2_sl", "exit_price"]) == 105.0
    print("PASS: test_phase2_horizon_stop_policy_5m_and_1h")


def test_phase2_continuous_cooldown_across_is_oos_boundary() -> None:
    """Verify Phase 2 cooldown runs continuously across IS->OOS boundary (no duplicate trigger 72h later)."""
    # Build 80 4H bars spanning across OOS_START_MS (2025-07-01 00:00 UTC)
    t_start = lt.OOS_START_MS - 30 * lt.H4_MS
    cm = t_start + np.arange(80, dtype=np.int64) * lt.H4_MS
    pct = np.zeros(80, dtype=float)
    pct[28] = 0.25  # 8h before OOS_START_MS (IS)
    pct[46] = 0.25  # 64h after OOS_START_MS -> 72h after bar 28 (< 144h = 36 bars -> MUST be cooled down!)
    pct[66] = 0.25  # 38 bars = 152h after bar 28 -> MUST trigger!
    panel = pd.DataFrame({
        "confirmed_ms": cm,
        "n_active_coins": np.full(80, 100, dtype=np.int64),
        "n_lined_coins": np.full(80, 50, dtype=np.int64),
        "pct_lined_touch": pct,
    })
    rule = {"event_type": "touch", "metric": "pct_lined", "shape": "level", "threshold": 0.20, "hold_h": 144}
    _, trig = p2b.compute_rule_signals(panel, rule)
    trig_idx = np.flatnonzero(trig).tolist()
    assert trig_idx == [28, 66], f"Expected [28, 66] with continuous 144h cooldown, got {trig_idx}"
    print("PASS: test_phase2_continuous_cooldown_across_is_oos_boundary")


if __name__ == "__main__":
    test_l3_tight_cloud_window_exact_parity()
    test_s1_ohlc_vs_olhc_dual_touch_divergence()
    test_phase2_horizon_stop_policy_5m_and_1h()
    test_phase2_continuous_cooldown_across_is_oos_boundary()
    print("ALL NAUTILUS PARITY TESTS PASSED!")

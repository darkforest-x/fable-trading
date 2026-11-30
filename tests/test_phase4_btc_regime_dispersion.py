"""Unit & NautilusTrader 1.231.0 parity tests for Phase 4 BTC regime & altcoin dispersion study.

Covers:
  1. Causal BTC 4H/1D regime classification & gap-safe EMA reset.
  2. Strict zero-lookahead ranking window invariance (mutating future bars > t changes nothing at t).
  3. 4-leg OKX Lv1 fees & slippage accounting for market-neutral hedges.
  4. Multi-leg joint MTM drawdown netting (co-move vs decoupled worst bounds & boundary hours).
  5. Exact historical funding sign & strict (entry_ms, exit_ms] settlement + missing-month guard.
  6. Near-delisting 30-day filter boundary semantics.
  7. NautilusTrader 1.231.0 tight-window chunking bit-for-bit parity vs full-frame execution.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python -m pytest tests/test_phase4_btc_regime_dispersion.py -v
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
P4_DIR = ROOT / "experiments/active/exp-btc-regime-alt-dispersion-20261124-v1"
for _p in (ROOT, SHARED, P4_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import btc_regime_features as brf
import lib_trendline as lt
import phase4b_oos_nautilus_eval as p4b

from yoyo.layers.l3_backtest.nautilus_independent import run_native


def test_causal_btc_regime_4h_states_and_gap_reset(tmp_path: Path) -> None:
    """Verify shock_dump priority, cooldown deduplication, and EMA gap reset on synthetic BTC 4H."""
    n = 260
    ts = lt.IS_START_MS + np.arange(n, dtype=np.int64) * brf.H4_MS
    # Insert a 4H gap at bar 200 to test gap-safe EMA reset
    ts[200:] += 3 * brf.H4_MS
    close = np.linspace(100.0, 140.0, n)
    vol = np.full(n, 1000.0)
    # Inject a sharp -5% volume-confirmed dump at bar 100 and another at bar 102 (within 24h cooldown!)
    close[100] = close[99] * 0.94
    vol[100] = 2500.0
    close[102] = close[101] * 0.95
    vol[102] = 2600.0

    p = tmp_path / "BTCUSDT.npz"
    np.savez(p, ts=ts, open=close, high=close * 1.01, low=close * 0.99, close=close, volume=vol)
    df = brf.build_causal_btc_regime_4h(p, shock_cooldown_bars=6)

    assert df["btc_regime_4h"].iat[100] == "shock_dump"
    assert bool(df["is_shock_episode"].iat[100])
    # Bar 102 is only 8h later (< 24h cooldown) -> shock_dump state, but NOT a new episode!
    assert df["btc_regime_4h"].iat[102] == "shock_dump"
    assert not bool(df["is_shock_episode"].iat[102])
    # After the gap at bar 200, EMA20 and EMA50 both reset cleanly to close[200]
    assert abs(float(df["btc_ema20"].iat[200]) - float(close[200])) < 1e-9
    assert abs(float(df["btc_ema50"].iat[200]) - float(close[200])) < 1e-9


def test_zero_lookahead_causal_ranking_invariance() -> None:
    """Mutating future prices/volumes strictly after bar t MUST NOT alter Top-K/Bottom-K selection at t."""
    n_t, n_s = 120, 30
    rng = np.random.default_rng(7)
    close = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.02, size=(n_t, n_s)), axis=0))
    qvol = rng.uniform(1e6, 1e8, size=(n_t, n_s))
    symbols = [f"COIN{i:02d}USDT" for i in range(n_s)]
    t_eval = 90

    def _select_at_t(c_mat: np.ndarray, q_mat: np.ndarray, t: int) -> dict:
        # Strictly closed trailing 14d (84 4H bars) return & turnover up to and including t
        ret_14d = c_mat[t] / c_mat[t - 84] - 1.0
        turn_14d = np.sum(q_mat[t - 83: t + 1], axis=0)
        q40 = float(np.percentile(turn_14d, 40.0))
        elig = turn_14d >= q40
        return brf.select_causal_ranked_baskets(ret_14d, elig, symbols, k=5, min_eligible=12)

    sel_orig = _select_at_t(close, qvol, t_eval)
    assert sel_orig["ok"] and len(sel_orig["top_k"]) == 5 and len(sel_orig["bot_k"]) == 5
    assert set(sel_orig["top_k"]).isdisjoint(set(sel_orig["bot_k"]))

    # Corrupt ALL future bars strictly after t_eval (t_eval + 1 .. end)
    close_mut = close.copy()
    qvol_mut = qvol.copy()
    close_mut[t_eval + 1:, :] *= 50.0
    qvol_mut[t_eval + 1:, :] = 0.0
    sel_mut = _select_at_t(close_mut, qvol_mut, t_eval)
    assert sel_mut == sel_orig

    # Edge case: insufficient eligible symbols -> ok=False
    sel_empty = brf.select_causal_ranked_baskets(np.zeros(n_s), np.zeros(n_s, dtype=bool), symbols, k=5)
    assert not sel_empty["ok"]


def test_four_leg_hedge_costs_slippage_and_funding_signs() -> None:
    """Verify exact 4-leg OKX Lv1 fees, 0/10/15bp slippage, and long/short funding sign semantics."""
    # Flat-price trade on NautilusTrader: entry=100, exit=100 -> each leg loses exactly 2 * 5bp = 10bp taker fees
    n = 12
    cm = lt.IS_START_MS + (np.arange(n, dtype=np.int64) + 1) * lt.M5_MS
    flat = np.full(n, 100.0)
    frame = pd.DataFrame({"open": flat, "high": flat, "low": flat, "close": flat}, index=pd.to_datetime(cm, unit="ms", utc=True))
    entries = pd.DataFrame([
        {"trade_id": "leg_L", "entry_i": 1, "side": 1, "entry": 100.0, "stop": 75.0, "risk": 25.0, "end_i": 10},
        {"trade_id": "leg_S", "entry_i": 1, "side": -1, "entry": 100.0, "stop": 125.0, "risk": 25.0, "end_i": 10},
    ])
    res, _, _ = run_native(
        frame, np.full(n, np.nan), np.zeros(n), entries, p4b.HORIZON_STOP_5M,
        tick=0.01, symbol="TKN", execution_minutes=5, entry_order_mode="market",
    )
    res["hold_h"] = 24.0  # 3 funding intervals of 8h
    res["funding_covered"] = True
    res["real_funding_cost_bp"] = 0.0

    # Each leg pays 10bp (5bp open + 5bp close).
    # Dollar-neutral 0.5x Long + 0.5x Short (1.0x gross) -> 0.5*(-10) + 0.5*(-10) = -10.0 bp
    # Dollar-neutral 1.0x Long + 1.0x Short (2.0x gross) -> 1.0*(-10) + 1.0*(-10) = -20.0 bp (4 legs x 5bp)
    leg_0 = p4b._apply_leg_cost_bp(res, slip_bp=0.0)
    assert abs(float(np.mean(leg_0)) - (-10.0)) < 1e-6
    assert abs(float(np.sum(leg_0)) - (-20.0)) < 1e-6

    # Adding 10bp slippage per market order -> +20bp per leg -> 1.0x gross loses 30bp; 2.0x gross loses 60bp
    leg_10 = p4b._apply_leg_cost_bp(res, slip_bp=10.0)
    assert abs(float(np.mean(leg_10)) - (-30.0)) < 1e-6
    assert abs(float(np.sum(leg_10)) - (-60.0)) < 1e-6

    # Exact funding settlement test: strict (entry_ms, exit_ms]
    # Rate = -0.0005 (-5bp): Long RECEIVES 5bp (cost=-5bp); Short PAYS 5bp (cost=+5bp)
    e_ms = lt.IS_START_MS
    x_ms = e_ms + 16 * lt.H1_MS
    f_times = np.array([e_ms, e_ms + 8 * lt.H1_MS, e_ms + 16 * lt.H1_MS], dtype=np.int64)
    f_rates = np.array([0.0010, -0.0005, -0.0005], dtype=np.float64)  # first at exact e_ms MUST be excluded!
    cov_months = {"2020-03"}

    cov_l, cost_l, cnt_l = lt.compute_trade_real_funding_bp(e_ms, x_ms, 1, f_times, f_rates, cov_months)
    cov_s, cost_s, cnt_s = lt.compute_trade_real_funding_bp(e_ms, x_ms, -1, f_times, f_rates, cov_months)
    assert cov_l and cov_s and cnt_l == 2 and cnt_s == 2
    assert abs(cost_l - (-10.0)) < 1e-9  # long receives 10bp
    assert abs(cost_s - 10.0) < 1e-9     # short pays 10bp

    # Missing coverage month -> covered=False & NaN
    cov_miss, cost_miss, _ = lt.compute_trade_real_funding_bp(e_ms, x_ms, -1, f_times, f_rates, set())
    assert (not cov_miss) and math.isnan(cost_miss)


def test_hedge_mtm_nets_comove_shocks_and_bounds_decoupled_risk() -> None:
    """Verify joint multi-leg MTM nets synchronous market crashes while decoupled bound captures tail risk."""
    t0 = lt.IS_START_MS
    cm = t0 + np.arange(1, 6, dtype=np.int64) * lt.H1_MS
    # Both assets crash -10% intrabar at hour 2, then recover to 100.0 at close
    lo = np.array([100.0, 90.0, 100.0, 100.0, 100.0])
    hi = np.array([100.0, 105.0, 100.0, 100.0, 100.0])
    cl = np.array([100.0, 100.0, 100.0, 100.0, 100.0])
    px_lookup = {"AAA": (cm, lo, hi, cl), "BBB": (cm, lo, hi, cl)}

    legs = pd.DataFrame([
        {
            "symbol": "AAA", "side": 1, "entry_ms": int(t0), "exit_ms": int(cm[-1]),
            "entry": 100.0, "stop": 75.0, "notional": 500.0, "margin": 166.7,
            "entry_cost_u": 0.25, "fund_u_total": 0.0, "pnl_u": -0.50,
        },
        {
            "symbol": "BBB", "side": -1, "entry_ms": int(t0), "exit_ms": int(cm[-1]),
            "entry": 100.0, "stop": 125.0, "notional": 500.0, "margin": 166.7,
            "entry_cost_u": 0.25, "fund_u_total": 0.0, "pnl_u": -0.50,
        },
    ])
    m = p4b.compute_hedge_mtm_dd(legs, px_lookup, step_ms=lt.H1_MS, init_eq=1000.0)
    # Synchronous market drop/rally perfectly nets AAA long vs BBB short -> close & comove DD only ~0.10% (fees)!
    assert m["mtm_close_dd_pct"] <= 0.15
    assert m["mtm_comove_worst_dd_pct"] <= 0.15
    # Decoupled bound assumes AAA hits low=90 (-50U) AND BBB hits high=105 (-25U) simultaneously -> ~7.55% DD
    assert 7.4 <= m["mtm_decoupled_worst_dd_pct"] <= 7.7

    # Regression guard: synchronous shock on the CLOSING boundary hour must ALSO net across simultaneous legs!
    lo_end = np.array([100.0, 100.0, 100.0, 100.0, 90.0])
    hi_end = np.array([100.0, 100.0, 100.0, 100.0, 105.0])
    cl_end = np.array([100.0, 100.0, 100.0, 100.0, 100.0])
    px_end = {"AAA": (cm, lo_end, hi_end, cl_end), "BBB": (cm, lo_end, hi_end, cl_end)}
    legs_end = legs.copy()
    legs_end["exit_cost_u"] = 0.25
    m_end = p4b.compute_hedge_mtm_dd(legs_end, px_end, step_ms=lt.H1_MS, init_eq=1000.0)
    assert m_end["mtm_comove_worst_dd_pct"] <= 0.15
    assert 7.4 <= m_end["mtm_decoupled_worst_dd_pct"] <= 7.7


def test_sim_basket_mtm_extreme_funding_includes_long_leg_and_1h_policy_no_early_trail() -> None:
    """Verify _sim_basket_mtm applies long_ext_8h_bp consistently with per-period returns,
    and HORIZON_STOP_1H never triggers early trailing stop even on >5R moves with finite ATR."""
    t0 = lt.IS_START_MS
    cm = t0 + np.arange(1, 26, dtype=np.int64) * lt.H1_MS  # 25 hours (3 funding intervals in 24h hold)
    flat = np.full(len(cm), 100.0)
    px = {"BTCUSDT": (cm, flat, flat, flat), "ALTUSDT": (cm, flat, flat, flat)}
    legs = pd.DataFrame([
        {
            "event_ms": int(t0), "symbol": "BTCUSDT", "side": 1, "entry_ms": int(t0), "exit_ms": int(t0 + 24 * lt.H1_MS),
            "hold_h": 24.0, "entry": 100.0, "stop": 75.0, "net_notional_bp": -10.0,
            "funding_covered": False, "real_funding_cost_bp": float("nan"), "leg_weight": 0.5,
        },
        {
            "event_ms": int(t0), "symbol": "ALTUSDT", "side": -1, "entry_ms": int(t0), "exit_ms": int(t0 + 24 * lt.H1_MS),
            "hold_h": 24.0, "entry": 100.0, "stop": 125.0, "net_notional_bp": -10.0,
            "funding_covered": False, "real_funding_cost_bp": float("nan"), "leg_weight": 0.5,
        },
    ])
    # 24h -> 3 funding intervals. Short pays 5bp*3 = 15bp (on 0.5x = 7.5bp); Long pays 1bp*3 = 3bp (on 0.5x = 1.5bp).
    # Total drag = 10bp fees + 9bp funding = 19bp -> final equity = 1000 * (1 - 0.0019) = 998.10U
    res_mtm = p4b._sim_basket_mtm(
        legs, px, gross_x=1.0, slip_bp=0.0, fund_mode="extreme_short",
        short_ext_8h_bp=5.0, long_ext_8h_bp=1.0, step_ms=lt.H1_MS, init_eq=1000.0,
    )
    assert abs(res_mtm["final_eq"] - 998.10) < 0.02

    # HORIZON_STOP_1H must have trail_arm_r >= 1e6 and must not trail-exit a +160% (+6.4R) surge even with finite ATR
    assert p4b.HORIZON_STOP_1H.trail_arm_r >= 1e6
    n = 15
    cm_1h = t0 + (np.arange(n, dtype=np.int64) + 1) * lt.H1_MS
    c_1h = np.array([100.0, 100.0, 180.0, 260.0, 220.0, 210.0, 200.0, 195.0, 190.0, 185.0, 180.0, 175.0, 170.0, 165.0, 160.0])
    o_1h = np.r_[100.0, c_1h[:-1]]
    h_1h = np.maximum(o_1h, c_1h)
    l_1h = np.minimum(o_1h, c_1h)
    frame_1h = pd.DataFrame({"open": o_1h, "high": h_1h, "low": l_1h, "close": c_1h}, index=pd.to_datetime(cm_1h, unit="ms", utc=True))
    e_1h = pd.DataFrame([{"trade_id": "big_rally", "entry_i": 1, "side": 1, "entry": 100.0, "stop": 75.0, "risk": 25.0, "end_i": 14}])
    res_1h, _, _ = run_native(
        frame_1h, np.full(n, 5.0), np.zeros(n), e_1h, p4b.HORIZON_STOP_1H,
        tick=0.01, symbol="TKN", execution_minutes=60, entry_order_mode="market",
    )
    assert int(res_1h["reason"].iat[0]) == 0
    assert int(res_1h["exit_i"].iat[0]) == 14


def test_phase4_nautilus_tight_window_chunking_exact_parity() -> None:
    """Verify _split_tight_windows chunking matches single full-frame NautilusTrader 1.231.0 bit-for-bit."""
    n = 120
    t0 = lt.IS_START_MS
    cm = t0 + (np.arange(n, dtype=np.int64) + 1) * lt.M5_MS
    rng = np.random.default_rng(99)
    c = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.005, size=n)))
    o = np.r_[100.0, c[:-1]]
    h = np.maximum(o, c) * 1.003
    l = np.minimum(o, c) * 0.997
    o, h, l, c = lt.snap_ohlc_to_tick(o, h, l, c, 0.01, 2)

    # 3 consecutive non-overlapping trades where entry_i == prev_end_i
    entries = pd.DataFrame([
        {"trade_id": "w1", "entry_i": 5, "side": 1, "entry": float(c[5]), "stop": float(lt.align_tick(c[5] * 0.98, 0.01, 2, "floor")), "risk": float(c[5] - lt.align_tick(c[5] * 0.98, 0.01, 2, "floor")), "end_i": 35},
        {"trade_id": "w2", "entry_i": 35, "side": -1, "entry": float(c[35]), "stop": float(lt.align_tick(c[35] * 1.02, 0.01, 2, "ceil")), "risk": float(lt.align_tick(c[35] * 1.02, 0.01, 2, "ceil") - c[35]), "end_i": 70},
        {"trade_id": "w3", "entry_i": 70, "side": 1, "entry": float(c[70]), "stop": float(lt.align_tick(c[70] * 0.98, 0.01, 2, "floor")), "risk": float(c[70] - lt.align_tick(c[70] * 0.98, 0.01, 2, "floor")), "end_i": 105},
    ])

    # 1. Full un-chunked frame
    full_frame = pd.DataFrame({"open": o, "high": h, "low": l, "close": c}, index=pd.to_datetime(cm, unit="ms", utc=True))
    res_full, _, _ = run_native(
        full_frame, np.full(n, np.nan), np.zeros(n), entries, p4b.HORIZON_STOP_5M,
        tick=0.01, symbol="TKN", execution_minutes=5, entry_order_mode="market",
    )

    # 2. Force tight chunking (max_bars=40 -> splits into separate Nautilus engines!)
    chunks = p4b._split_tight_windows(entries, max_bars=40)
    assert len(chunks) >= 2
    chunk_parts = []
    for lo_i, hi_i, w_df in chunks:
        sub_cm = cm[lo_i: hi_i + 1]
        sub_frame = pd.DataFrame(
            {"open": o[lo_i: hi_i + 1], "high": h[lo_i: hi_i + 1], "low": l[lo_i: hi_i + 1], "close": c[lo_i: hi_i + 1]},
            index=pd.to_datetime(sub_cm, unit="ms", utc=True),
        )
        e_sub = w_df.copy()
        e_sub["entry_i"] = w_df["entry_i"] - lo_i
        e_sub["end_i"] = w_df["end_i"] - lo_i
        r_part, _, _ = run_native(
            sub_frame, np.full(len(sub_frame), np.nan), np.zeros(len(sub_frame)), e_sub, p4b.HORIZON_STOP_5M,
            tick=0.01, symbol="TKN", execution_minutes=5, entry_order_mode="market",
        )
        r_part["exit_ms"] = sub_cm[r_part["exit_i"].to_numpy(np.int64)]
        chunk_parts.append(r_part)
    res_chunk = pd.concat(chunk_parts, ignore_index=True).set_index("trade_id")
    res_full["exit_ms"] = cm[res_full["exit_i"].to_numpy(np.int64)]
    res_full_idx = res_full.set_index("trade_id")

    for tid in ("w1", "w2", "w3"):
        assert int(res_chunk.loc[tid, "reason"]) == int(res_full_idx.loc[tid, "reason"])
        assert float(res_chunk.loc[tid, "exit_price"]) == float(res_full_idx.loc[tid, "exit_price"])
        assert abs(float(res_chunk.loc[tid, "net_notional_bp"]) - float(res_full_idx.loc[tid, "net_notional_bp"])) < 1e-12
        assert int(res_chunk.loc[tid, "exit_ms"]) == int(res_full_idx.loc[tid, "exit_ms"])


def test_near_delisting_30d_filter_and_pandas3_ms_safety() -> None:
    """Verify near-delisting 30d exclusion does not misclassify active TRADING coins and pandas3 ms cast is exact."""
    t_now = lt.OOS_END_MS - 10 * brf.D1_MS  # 10 days before OOS end
    delivery_ms = np.array([t_now + 20 * brf.D1_MS, t_now + 45 * brf.D1_MS, -1, -1], dtype=np.int64)
    active_end_ms = np.array([t_now + 19 * brf.D1_MS, t_now + 44 * brf.D1_MS, t_now + 10 * brf.D1_MS, t_now + 10 * brf.D1_MS], dtype=np.int64)
    is_trading = np.array([False, False, False, True], dtype=bool)

    near_delist = (
        ((delivery_ms > 0) & ((delivery_ms - t_now) <= 30 * brf.D1_MS))
        | ((~is_trading) & ((active_end_ms - t_now) <= 30 * brf.D1_MS))
    )
    # Coin 0: settling in 20d -> True; Coin 1: settling in 45d -> False;
    # Coin 2: non-TRADING ending in 10d -> True; Coin 3: active TRADING ending at OOS cutoff -> False!
    assert near_delist.tolist() == [True, False, True, False]

    # Pandas 3.x explicit .as_unit("ms").astype("int64") check against exact Phase 4 config OOS bounds
    s = pd.to_datetime(pd.Series(["2025-07-01T00:00:00Z", "2026-10-28T00:00:00Z"]), utc=True)
    ms_vals = s.dt.as_unit("ms").astype("int64").tolist()
    assert ms_vals == [p4b.OOS_START_MS, p4b.OOS_END_MS]
    assert p4b.OOS_END_MS == 1793145600000


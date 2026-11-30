"""Phase 1: Full-Market Survivor-Bias-Corrected V1.9 L3 + S1 Backtest & Audit in NautilusTrader 1.231.0.

Executes:
1. Primary 632-coin 5m NautilusTrader 1.231.0 backtest (execution_minutes=5, entry_order_mode='market')
   for frozen L3 (240h & 2400h) and S1 (tp_5r, 336h, OHLC + OLHC dual paths), with 1:2 matched controls
   (L3 has both unconditional AND BTC-4H-bull-conditioned controls).
2. Complete 680-coin 1H survivor-bias-free sensitivity audit (main632 + delisted29 + new2026_19).
3. Exact historical funding settlement on the fully covered trade subset + fixed slippage (0/10/15bp)
   and funding stress tests.
4. Equal-risk (1.0% / 1.2% / 1.5%) portfolio & complete hourly MTM drawdown audit (strict sum(margin)<=equity
   vs legacy uncapped margin), evaluated separately for IS, sealed OOS, and FULL, plus yearly attribution.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-trendline4h-l3s1-fullmarket-20261124-v1/run_phase1.py
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(ROOT))

import lib_trendline as lt

from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

CFG = json.loads((HERE / "config.json").read_text())

MAKER_FEE = float(CFG["costs"]["maker_fee"])
TAKER_FEE = float(CFG["costs"]["taker_fee"])
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
OOS_END_MS = int(CFG["splits"]["oos_end_ms"])
MAJORS = {"BTCUSDT", "ETHUSDT", "SOLUSDT"}

STRUCT_POLICY = ExitPolicy(
    opposite_hour_exit=True,
    hour_exit_from_entry=True,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)

STATIC_POLICY_OHLC = ExitPolicy(
    trail_arm_r=float("inf"),
    opposite_hour_exit=False,
    round_trip_cost=0.0,
    target_from_entry=True,
    intrabar_path="OHLC",
    monotone_segments=True,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)

STATIC_POLICY_OLHC = ExitPolicy(
    trail_arm_r=float("inf"),
    opposite_hour_exit=False,
    round_trip_cost=0.0,
    target_from_entry=True,
    intrabar_path="OLHC",
    monotone_segments=True,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)


def split_label(ms: int) -> str:
    if IS_START_MS <= ms < OOS_START_MS:
        return "IS"
    if OOS_START_MS <= ms < OOS_END_MS:
        return "OOS"
    return "OUT"


def _extract_s1_signals_for_symbol(
    sym: str,
    pool: str,
    lines_sym: pd.DataFrame,
    ts4: np.ndarray,
    h4: np.ndarray,
    c4: np.ndarray,
    atr4: np.ndarray,
    tick: float,
    dec: int,
) -> tuple[list[dict[str, Any]], int]:
    """Extract causal S1 (4H confirmed break -> reclaim below line short) signals with all bug fixes."""
    if lines_sym.empty or len(ts4) == 0:
        return [], 0
    idx4_by_close = {int(ts4[i]) + lt.H4_MS: i for i in range(len(ts4))}
    out: list[dict[str, Any]] = []
    skipped_bad_tp = 0

    brk_lines = lines_sym[lines_sym["is_4h_break"].astype(bool)]
    for ln in brk_lines.itertuples(index=False):
        ret_bar = idx4_by_close.get(int(ln.break_close_ms))
        if ret_bar is None or ret_bar < 1:
            continue
        a_ms, a_px = int(ln.a_ms), float(ln.a_price)
        b_ms, b_px = int(ln.b_ms), float(ln.b_price)
        if a_ms >= b_ms:
            continue
        slope = (b_px - a_px) / float(b_ms - a_ms)

        # Peak starts from the 2-bar confirmed breakout candles (both verified contiguous)
        peak_hi = max(float(h4[ret_bar - 1]), float(h4[ret_bar]))
        for step in range(1, 31):  # up to 30 4H bars (5 days) after confirmation
            j = ret_bar + step
            if j >= len(ts4):
                break
            # Stop watching across any 4H data gap!
            if int(ts4[j]) - int(ts4[j - 1]) != lt.H4_MS:
                break
            t_j = int(ts4[j])
            rec_close_ms = t_j + lt.H4_MS
            if rec_close_ms >= OOS_END_MS:
                break
            lv_j = b_px + slope * float(t_j - b_ms)
            # Protect against negative/zero extrapolated downward line!
            if not math.isfinite(lv_j) or lv_j <= 0.0:
                break
            peak_hi = max(peak_hi, float(h4[j]))
            if (peak_hi / lv_j - 1.0) > 0.065:
                break
            if float(c4[j]) < lv_j:
                if rec_close_ms < IS_START_MS:
                    break
                atr_j = float(atr4[j])
                if not math.isfinite(atr_j) or atr_j <= 0.0:
                    break
                raw_stop = max(peak_hi, float(c4[j]) + 0.5 * atr_j)
                geom = lt.compute_confirm_close_stop(-1, float(c4[j]), raw_stop, tick, dec)
                if geom is None:
                    break
                entry_px, stop_px, risk = geom
                raw_tp = entry_px - 5.0 * risk
                tp_px = lt.align_tick(raw_tp, tick, dec, "floor")
                if tp_px <= 2.0 * tick or (entry_px - tp_px) < tick * (1.0 - 1e-7):
                    skipped_bad_tp += 1
                    break
                out.append({
                    "symbol": sym,
                    "pool": pool,
                    "scenario": "S1_4h_break_reclaim_short",
                    "side": -1,
                    "confirm_close_ms": rec_close_ms,
                    "split": split_label(rec_close_ms),
                    "entry": entry_px,
                    "stop": stop_px,
                    "risk": risk,
                    "target_price": tp_px,
                    "tick": tick,
                    "dec": dec,
                    "line_id": str(ln.line_id),
                })
                break
    return out, skipped_bad_tp


def _extract_l3_signals_for_symbol(
    sym: str,
    pool: str,
    ev1_sym: pd.DataFrame,
    ts1: np.ndarray,
    c1: np.ndarray,
    h1_bull: np.ndarray,
    btc_bull_by_4h_close: dict[int, bool],
    tick: float,
    dec: int,
) -> list[dict[str, Any]]:
    """Extract causal L3 (1H first break + own 1H bull + BTC 4H bull) signals with all bug fixes."""
    if ev1_sym.empty or len(ts1) == 0:
        return []
    idx1_by_close = {int(ts1[i]) + lt.H1_MS: i for i in range(len(ts1))}
    out: list[dict[str, Any]] = []

    brks = ev1_sym[ev1_sym["kind"] == "break"]
    for e in brks.itertuples(index=False):
        c_ms = int(e.confirmed_ms)
        if not (IS_START_MS <= c_ms < OOS_END_MS):
            continue
        pbl = float(e.prebreak_low)
        if not math.isfinite(pbl) or pbl <= 0.0:
            continue
        j1 = idx1_by_close.get(c_ms)
        if j1 is None:
            continue
        if not bool(h1_bull[j1]):
            continue
        # Strict BTC 4H green cloud lookup: missing BTC data MUST return False (never True!)
        h4_boundary = (c_ms // lt.H4_MS) * lt.H4_MS
        if btc_bull_by_4h_close.get(h4_boundary) is not True:
            continue
        geom = lt.compute_confirm_close_stop(1, float(c1[j1]), pbl, tick, dec)
        if geom is None:
            continue
        entry_px, stop_px, risk = geom
        out.append({
            "symbol": sym,
            "pool": pool,
            "scenario": "L3_1h_break_btc_bull_long",
            "side": 1,
            "confirm_close_ms": c_ms,
            "split": split_label(c_ms),
            "entry": entry_px,
            "stop": stop_px,
            "risk": risk,
            "target_price": float("nan"),
            "tick": tick,
            "dec": dec,
            "line_id": f"{sym}|{int(e.a_ms)}|{int(e.b_ms)}",
        })
    return out


def _draw_matched_controls_for_symbol(
    sym: str,
    pool: str,
    signals: list[dict[str, Any]],
    eligible_close_ms: np.ndarray,
    eligible_close_px: np.ndarray,
    eligible_block: np.ndarray,
    eligible_has_next: np.ndarray,
    btc_bull_by_4h_close: dict[int, bool],
    tick: float,
    dec: int,
    seed: int,
) -> list[dict[str, Any]]:
    """Draw 1:2 matched controls strictly within the same split (IS or OOS), block, and ±720h window.

    L3 receives TWO separate control sets:
      - ``control_uncond``: unconditional matched longs
      - ``control_btc_bull``: BTC-4H-bull-conditioned matched longs
    S1 receives ``control_uncond``.
    """
    if not signals or len(eligible_close_ms) == 0:
        return []
    rng = np.random.default_rng(seed)
    idx_by_ms = {int(t): i for i, t in enumerate(eligible_close_ms)}
    n = len(eligible_close_ms)
    split_arr = np.array([split_label(int(t)) for t in eligible_close_ms])
    btc_bull_arr = np.array(
        [btc_bull_by_4h_close.get((int(t) // lt.H4_MS) * lt.H4_MS) is True for t in eligible_close_ms],
        dtype=bool,
    )
    radius_ms = 720 * lt.H1_MS
    guard_ms = 12 * lt.H1_MS
    ctrl_gap_ms = 6 * lt.H1_MS

    rows: list[dict[str, Any]] = []
    # Group signals by scenario so taken masks stay clean per scenario & control type
    by_scen: dict[str, list[dict[str, Any]]] = {}
    for s in signals:
        by_scen.setdefault(s["scenario"], []).append(s)

    for scen, sig_list in by_scen.items():
        sig_list = sorted(sig_list, key=lambda x: x["confirm_close_ms"])
        # Emit signals first
        for s in sig_list:
            srow = dict(s)
            srow["kind"] = "signal"
            srow["group_id"] = f"{sym}:{scen}:{s['confirm_close_ms']}"
            rows.append(srow)

        ctrl_kinds = ["control_uncond", "control_btc_bull"] if scen == "L3_1h_break_btc_bull_long" else ["control_uncond"]
        for ckind in ctrl_kinds:
            taken = np.zeros(n, dtype=bool)
            for s in sig_list:
                cm = int(s["confirm_close_ms"])
                lo_g = int(np.searchsorted(eligible_close_ms, cm - guard_ms, side="left"))
                hi_g = int(np.searchsorted(eligible_close_ms, cm + guard_ms, side="right"))
                taken[lo_g:hi_g] = True

            for s in sig_list:
                cm = int(s["confirm_close_ms"])
                si = idx_by_ms.get(cm)
                if si is None:
                    continue
                side = int(s["side"])
                rel_risk = float(s["risk"]) / float(s["entry"])
                blk = int(eligible_block[si])
                sp = str(s["split"])

                lo_w = int(np.searchsorted(eligible_close_ms, cm - radius_ms, side="left"))
                hi_w = int(np.searchsorted(eligible_close_ms, cm + radius_ms, side="right"))
                if hi_w <= lo_w:
                    continue
                sub_mask = (
                    eligible_has_next[lo_w:hi_w]
                    & (~taken[lo_w:hi_w])
                    & (eligible_block[lo_w:hi_w] == blk)
                    & (split_arr[lo_w:hi_w] == sp)
                )
                if ckind == "control_btc_bull":
                    sub_mask = sub_mask & btc_bull_arr[lo_w:hi_w]
                cand = lo_w + np.flatnonzero(sub_mask)
                if len(cand) == 0:
                    continue
                draws = min(2, len(cand))
                chosen = rng.choice(cand, size=draws, replace=False)
                for ci in chosen:
                    ci = int(ci)
                    t_c = int(eligible_close_ms[ci])
                    lo_t = int(np.searchsorted(eligible_close_ms, t_c - ctrl_gap_ms, side="left"))
                    hi_t = int(np.searchsorted(eligible_close_ms, t_c + ctrl_gap_ms, side="right"))
                    taken[lo_t:hi_t] = True

                    px = lt.align_tick(float(eligible_close_px[ci]), tick, dec, "nearest")
                    if px <= 2.0 * tick:
                        continue
                    dist = max(2.0 * tick, rel_risk * px)
                    if side == 1:
                        c_stop = lt.align_tick(px - dist, tick, dec, "floor")
                        c_risk = px - c_stop
                        c_tp = float("nan")
                    else:
                        c_stop = lt.align_tick(px + dist, tick, dec, "ceil")
                        c_risk = c_stop - px
                        c_tp = lt.align_tick(px - 5.0 * c_risk, tick, dec, "floor")
                        if c_tp <= 2.0 * tick or (px - c_tp) < tick * (1.0 - 1e-7):
                            continue
                    if c_stop <= 0.0 or c_risk < 2.0 * tick * (1.0 - 1e-7):
                        continue
                    rows.append({
                        "symbol": sym,
                        "pool": pool,
                        "scenario": scen,
                        "side": side,
                        "confirm_close_ms": t_c,
                        "split": sp,
                        "entry": px,
                        "stop": c_stop,
                        "risk": c_risk,
                        "target_price": c_tp,
                        "tick": tick,
                        "dec": dec,
                        "line_id": s["line_id"],
                        "kind": ckind,
                        "group_id": f"{sym}:{scen}:{cm}",
                    })
    return rows


def _run_nautilus_blocks(
    close_ms_arr: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    hour_dir: np.ndarray,
    block_arr: np.ndarray,
    entries_df: pd.DataFrame,
    policy: ExitPolicy,
    tick: float,
    execution_minutes: int,
    entry_order_mode: str,
    max_hold_bars: int,
) -> pd.DataFrame:
    """Run NautilusTrader 1.231.0 across tight merged trade windows per contiguous block."""
    if entries_df.empty:
        return pd.DataFrame()
    out_frames: list[pd.DataFrame] = []
    step_ms = execution_minutes * 60 * 1000

    # Pre-index reversal closes when hour_exit_from_entry is active: a trade with
    # opposite_hour_exit + hour_exit_from_entry can NEVER survive past the first
    # subsequent bar where hour_dir == -side, so bounding the Nautilus replay window
    # at min(blk_hi, entry_i + max_hold_bars, first_rev_i + 1) is bit-for-bit identical
    # while avoiding stitching 100-day idle tails into multi-year monolithic frames.
    rev_idx_by_side: dict[int, np.ndarray] = {}
    if policy.hour_exit_from_entry and policy.opposite_hour_exit:
        rev_idx_by_side[1] = np.flatnonzero(hour_dir == -1.0)
        rev_idx_by_side[-1] = np.flatnonzero(hour_dir == 1.0)

    for blk_id, bg in entries_df.groupby("block"):
        blk_idx = np.flatnonzero(block_arr == blk_id)
        if len(blk_idx) < 2:
            continue
        blk_lo = int(blk_idx[0])
        blk_hi = int(blk_idx[-1])

        bg = bg.copy()
        if entry_order_mode == "market_open":
            # entry_i is the bar whose open fills; end_i can be up to blk_hi
            bg["end_i"] = np.minimum(blk_hi, bg["entry_i"].to_numpy(np.int64) + max_hold_bars - 1)
            valid = bg["entry_i"] <= bg["end_i"]
        else:
            raw_ends = np.minimum(blk_hi, bg["entry_i"].to_numpy(np.int64) + max_hold_bars)
            if rev_idx_by_side:
                tight_ends = raw_ends.copy()
                ei_arr = bg["entry_i"].to_numpy(np.int64)
                sd_arr = bg["side"].to_numpy(np.int64)
                for k_row in range(len(ei_arr)):
                    revs = rev_idx_by_side[int(sd_arr[k_row])]
                    pos = int(np.searchsorted(revs, ei_arr[k_row], side="right"))
                    if pos < len(revs):
                        first_rev = int(revs[pos])
                        if first_rev <= raw_ends[k_row]:
                            tight_ends[k_row] = min(int(raw_ends[k_row]), first_rev + 1)
                raw_ends = tight_ends
            bg["end_i"] = raw_ends
            valid = bg["entry_i"] < bg["end_i"]
        bg = bg[valid]
        if bg.empty:
            continue

        windows = lt.merge_trade_windows(bg)
        for w_lo, w_hi, w_df in windows:
            # Ensure tight window stays inside contiguous block
            w_lo = max(blk_lo, int(w_lo))
            w_hi = min(blk_hi, int(w_hi))
            if entry_order_mode != "market_open" and w_hi <= w_lo:
                continue
            sub_cm = close_ms_arr[w_lo: w_hi + 1]
            frame = pd.DataFrame(
                {
                    "open": o[w_lo: w_hi + 1],
                    "high": h[w_lo: w_hi + 1],
                    "low": l[w_lo: w_hi + 1],
                    "close": c[w_lo: w_hi + 1],
                },
                index=pd.to_datetime(sub_cm, unit="ms", utc=True),
            )
            e_dict: dict[str, Any] = {
                "trade_id": w_df["trade_id"].to_numpy(),
                "entry_i": w_df["entry_i"].to_numpy(np.int64) - w_lo,
                "side": w_df["side"].to_numpy(np.int64),
                "entry": w_df["entry"].to_numpy(float),
                "stop": w_df["stop"].to_numpy(float),
                "risk": w_df["risk"].to_numpy(float),
                "end_i": w_df["end_i"].to_numpy(np.int64) - w_lo,
            }
            if policy.target_from_entry:
                e_dict["target_price"] = w_df["target_price"].to_numpy(float)
            e_frame = pd.DataFrame(e_dict)

            res_rows, _, _ = run_native(
                frame,
                np.full(len(frame), np.nan, dtype=np.float64),
                hour_dir[w_lo: w_hi + 1],
                e_frame,
                policy,
                tick=tick,
                symbol="TKN",
                execution_minutes=execution_minutes,
                entry_order_mode=entry_order_mode,
            )
            # Compute exact exit_ms & hold_h from timestamps
            entry_ms_vec = sub_cm[res_rows["entry_i"].to_numpy(np.int64)]
            if entry_order_mode == "market_open":
                entry_ms_vec = entry_ms_vec - step_ms
            exit_ms_vec = sub_cm[res_rows["exit_i"].to_numpy(np.int64)]
            res_rows["entry_ms"] = entry_ms_vec.astype(np.int64)
            res_rows["exit_ms"] = exit_ms_vec.astype(np.int64)
            res_rows["hold_h"] = (res_rows["exit_ms"] - res_rows["entry_ms"]) / float(lt.H1_MS)
            max_hold_h_cfg = (max_hold_bars * execution_minutes) / 60.0
            end_cens = (res_rows["reason"] == 0) & (res_rows["exit_ms"] >= OOS_END_MS - step_ms)
            gap_cens = (res_rows["reason"] == 0) & (~end_cens) & (res_rows["hold_h"] < max_hold_h_cfg - 0.5)
            res_rows["end_censored"] = end_cens.astype(int)
            res_rows["gap_censored"] = gap_cens.astype(int)
            out_frames.append(res_rows)

    if not out_frames:
        return pd.DataFrame()
    return pd.concat(out_frames, ignore_index=True)


def _worker_run_5m_symbol(task: tuple[str, float, int, int, dict[int, bool], pd.DataFrame, pd.DataFrame, list[str]]) -> dict[str, Any]:
    """Worker: extract signals + controls, run 5m NautilusTrader (L3 240h/2400h + S1 OHLC/OLHC), attach real funding."""
    sym, tick, dec, sym_seed, btc_bull_by_4h, lines_sym, ev1_sym, fund_months = task

    # Load 1H, 4H, 5m truncated cleanly to OOS_END_MS
    z5 = np.load(SHARED / "data_5m" / f"{sym}.npz")
    m5_keep = (z5["ts"] + lt.M5_MS) <= OOS_END_MS
    ts5 = z5["ts"][m5_keep]
    if len(ts5) < 24:
        return {"symbol": sym, "results": [], "skipped_bad_tp": 0, "skipped_no_bar": 0}
    o5, h5, l5, c5 = lt.snap_ohlc_to_tick(
        z5["open"][m5_keep], z5["high"][m5_keep], z5["low"][m5_keep], z5["close"][m5_keep], tick, dec,
    )

    z1 = np.load(SHARED / "data_1h" / f"{sym}.npz")
    m1_keep = (z1["ts"] + lt.H1_MS) <= OOS_END_MS
    ts1 = z1["ts"][m1_keep]
    _o1, _h1, _l1, c1 = lt.snap_ohlc_to_tick(
        z1["open"][m1_keep], z1["high"][m1_keep], z1["low"][m1_keep], z1["close"][m1_keep], tick, dec,
    )

    z4 = np.load(SHARED / "data_4h" / f"{sym}.npz")
    m4_keep = (z4["ts"] + lt.H4_MS) <= OOS_END_MS
    ts4 = z4["ts"][m4_keep]
    _o4, h4, l4, c4 = lt.snap_ohlc_to_tick(
        z4["open"][m4_keep], z4["high"][m4_keep], z4["low"][m4_keep], z4["close"][m4_keep], tick, dec,
    )

    # Global contiguous-segment indicators (strictly reset across gaps!)
    e20_1h = lt.compute_segmented_ema(ts1, c1, lt.H1_MS, 20)
    e50_1h = lt.compute_segmented_ema(ts1, c1, lt.H1_MS, 50)
    h1_bull = e20_1h > e50_1h
    h1_cloud_by_close_ms = {
        int(ts1[i]) + lt.H1_MS: (1.0 if bool(h1_bull[i]) else -1.0)
        for i in range(len(ts1))
    }
    atr4 = lt.compute_segmented_pine_atr(ts4, h4, l4, c4, lt.H4_MS, length=14)

    # 5m contiguous blocks & close_ms lookup
    cm5 = ts5 + lt.M5_MS
    brk5 = np.flatnonzero(np.diff(ts5) != lt.M5_MS) + 1
    blk5 = np.zeros(len(ts5), dtype=np.int64)
    blk5[brk5] = 1
    blk5 = np.cumsum(blk5)
    idx5_by_close = {int(t): i for i, t in enumerate(cm5)}

    # Map precomputed 1H cloud direction onto exact 1H-closing 5m bars (0.0 on intermediate 5m bars)
    hour_dir_5m = np.array([h1_cloud_by_close_ms.get(int(t), 0.0) for t in cm5], dtype=np.float64)

    # Extract causal L3 & S1 signals
    l3_sigs = _extract_l3_signals_for_symbol(sym, "main632", ev1_sym, ts1, c1, h1_bull, btc_bull_by_4h, tick, dec)
    s1_sigs, skipped_bad_tp = _extract_s1_signals_for_symbol(sym, "main632", lines_sym, ts4, h4, c4, atr4, tick, dec)
    all_sigs = l3_sigs + s1_sigs
    if not all_sigs:
        return {"symbol": sym, "results": [], "skipped_bad_tp": skipped_bad_tp, "skipped_no_bar": 0}

    # Build eligible hourly-close table mapped onto 5m blocks for 1:2 matched controls
    elig_ms_list = []
    elig_px_list = []
    elig_blk_list = []
    elig_has_next_list = []
    for i1 in range(len(ts1)):
        cm = int(ts1[i1]) + lt.H1_MS
        i5 = idx5_by_close.get(cm)
        if i5 is None:
            continue
        has_next = (i5 + 1 < len(ts5)) and (blk5[i5 + 1] == blk5[i5])
        elig_ms_list.append(cm)
        elig_px_list.append(float(c5[i5]))
        elig_blk_list.append(int(blk5[i5]))
        elig_has_next_list.append(has_next)

    trades_list = _draw_matched_controls_for_symbol(
        sym,
        "main632",
        all_sigs,
        np.array(elig_ms_list, dtype=np.int64),
        np.array(elig_px_list, dtype=np.float64),
        np.array(elig_blk_list, dtype=np.int64),
        np.array(elig_has_next_list, dtype=bool),
        btc_bull_by_4h,
        tick,
        dec,
        seed=sym_seed,
    )
    if not trades_list:
        return {"symbol": sym, "results": [], "skipped_bad_tp": skipped_bad_tp, "skipped_no_bar": 0}

    tdf = pd.DataFrame(trades_list)
    # Map each trade onto exact 5m entry_i and ensure entry == c5[entry_i]
    valid_rows = []
    skipped_no_bar = 0
    for r in tdf.itertuples(index=False):
        i5 = idx5_by_close.get(int(r.confirm_close_ms))
        if i5 is None or i5 + 1 >= len(ts5) or blk5[i5 + 1] != blk5[i5]:
            skipped_no_bar += 1
            continue
        # Re-verify entry equals snapped 5m close
        px = float(c5[i5])
        side = int(r.side)
        stop = float(r.stop)
        risk = side * (px - stop)
        if risk < tick * (1.0 - 1e-7):
            skipped_no_bar += 1
            continue
        tp = float(r.target_price)
        if side == -1 and (not math.isfinite(tp) or tp <= 0.0 or (px - tp) < tick * (1.0 - 1e-7)):
            skipped_no_bar += 1
            continue
        row = r._asdict()
        row["entry"] = px
        row["risk"] = risk
        row["entry_i"] = i5
        row["block"] = int(blk5[i5])
        valid_rows.append(row)

    if not valid_rows:
        return {"symbol": sym, "results": [], "skipped_bad_tp": skipped_bad_tp, "skipped_no_bar": skipped_no_bar}

    vdf = pd.DataFrame(valid_rows).reset_index(drop=True)
    vdf["trade_id"] = [f"p1_{sym}_{i:05d}" for i in range(len(vdf))]

    # Load funding for exact trade settlement
    f_path = SHARED / "funding_index" / f"{sym}.npz"
    if f_path.exists():
        zf = np.load(f_path)
        f_times, f_rates = zf["times"], zf["rates"]
        f_mset = set(fund_months)
    else:
        f_times = np.empty(0, dtype=np.int64)
        f_rates = np.empty(0, dtype=np.float64)
        f_mset = set()

    meta_cols = ["trade_id", "symbol", "pool", "scenario", "kind", "group_id", "split", "confirm_close_ms", "line_id"]
    out_parts: list[pd.DataFrame] = []

    # 1. L3 (240h frozen baseline + mathematically exact 2400h uncapped sensitivity:
    #    only trades that actually hit the 240h timeout inside a continuing block can differ)
    l3_in = vdf[vdf["scenario"] == "L3_1h_break_btc_bull_long"]
    if not l3_in.empty:
        res_240 = _run_nautilus_blocks(
            cm5, o5, h5, l5, c5, hour_dir_5m, blk5, l3_in,
            STRUCT_POLICY, tick, execution_minutes=5, entry_order_mode="market",
            max_hold_bars=240 * 12,
        )
        if not res_240.empty:
            res_240["exit_arm"] = "L3_h1_cloud_240h"
            res_240["path_mode"] = "NA_NO_TP"
            res_240 = res_240.merge(l3_in[meta_cols], on="trade_id", how="left")
            out_parts.append(res_240)

            # Identify trades that timed out at 240h (reason==0 and hold_h >= 239.9)
            timed_ids = set(res_240.loc[(res_240["reason"] == 0) & (res_240["hold_h"] >= 239.5), "trade_id"])
            res_2400_parts = [res_240[~res_240["trade_id"].isin(timed_ids)].assign(exit_arm="L3_h1_cloud_2400h")]
            if timed_ids:
                l3_rerun = l3_in[l3_in["trade_id"].isin(timed_ids)]
                r2400 = _run_nautilus_blocks(
                    cm5, o5, h5, l5, c5, hour_dir_5m, blk5, l3_rerun,
                    STRUCT_POLICY, tick, execution_minutes=5, entry_order_mode="market",
                    max_hold_bars=2400 * 12,
                )
                if not r2400.empty:
                    r2400["exit_arm"] = "L3_h1_cloud_2400h"
                    r2400["path_mode"] = "NA_NO_TP"
                    r2400 = r2400.merge(l3_rerun[meta_cols], on="trade_id", how="left")
                    res_2400_parts.append(r2400)
            out_parts.append(pd.concat(res_2400_parts, ignore_index=True))

    # 2. S1 (tp_5r, 336h, OHLC + exact OLHC dual-path sensitivity:
    #    any trade whose [entry_i+1 .. exit_i] contains a 5m bar touching BOTH stop and target
    #    is explicitly re-executed in NautilusTrader under OLHC; all strictly single-touch trades
    #    are mathematically identical between OHLC and OLHC.)
    s1_in = vdf[vdf["scenario"] == "S1_4h_break_reclaim_short"]
    if not s1_in.empty:
        res_ohlc = _run_nautilus_blocks(
            cm5, o5, h5, l5, c5, np.zeros(len(ts5), dtype=np.float64), blk5, s1_in,
            STATIC_POLICY_OHLC, tick, execution_minutes=5, entry_order_mode="market",
            max_hold_bars=336 * 12,
        )
        if not res_ohlc.empty:
            res_ohlc["exit_arm"] = "S1_tp5r_336h"
            res_ohlc["path_mode"] = "OHLC"
            res_ohlc = res_ohlc.merge(s1_in[meta_cols], on="trade_id", how="left")
            out_parts.append(res_ohlc)

            # Detect any trade with an ambiguous/dual-touch 5m bar across its active lifetime
            eps = tick * 1e-6
            dual_ids: set[str] = set()
            s1_lookup = s1_in.set_index("trade_id")
            for r in res_ohlc.itertuples(index=False):
                if int(r.ambiguous) == 1:
                    dual_ids.add(str(r.trade_id))
                    continue
                src_row = s1_lookup.loc[str(r.trade_id)]
                ei_g = int(src_row["entry_i"])
                xi_g = idx5_by_close.get(int(r.exit_ms), ei_g)
                if xi_g > ei_g:
                    sl_hi = h5[ei_g + 1: xi_g + 1]
                    sl_lo = l5[ei_g + 1: xi_g + 1]
                    if np.any((sl_hi >= float(src_row["stop"]) - eps) & (sl_lo <= float(src_row["target_price"]) + eps)):
                        dual_ids.add(str(r.trade_id))

            olhc_parts = [res_ohlc[~res_ohlc["trade_id"].isin(dual_ids)].assign(path_mode="OLHC")]
            if dual_ids:
                s1_dual = s1_in[s1_in["trade_id"].isin(dual_ids)]
                r_olhc = _run_nautilus_blocks(
                    cm5, o5, h5, l5, c5, np.zeros(len(ts5), dtype=np.float64), blk5, s1_dual,
                    STATIC_POLICY_OLHC, tick, execution_minutes=5, entry_order_mode="market",
                    max_hold_bars=336 * 12,
                )
                if not r_olhc.empty:
                    r_olhc["exit_arm"] = "S1_tp5r_336h"
                    r_olhc["path_mode"] = "OLHC"
                    r_olhc = r_olhc.merge(s1_dual[meta_cols], on="trade_id", how="left")
                    olhc_parts.append(r_olhc)
            out_parts.append(pd.concat(olhc_parts, ignore_index=True))

    if not out_parts:
        return {"symbol": sym, "results": [], "skipped_bad_tp": skipped_bad_tp, "skipped_no_bar": skipped_no_bar}

    full = pd.concat(out_parts, ignore_index=True)
    # Attach exact historical funding on every executed trade
    cov_flags = []
    fund_bps = []
    fund_ns = []
    for r in full.itertuples(index=False):
        cov, cbp, nev = lt.compute_trade_real_funding_bp(
            int(r.entry_ms), int(r.exit_ms), int(r.side), f_times, f_rates, f_mset,
        )
        cov_flags.append(cov)
        fund_bps.append(cbp)
        fund_ns.append(nev)
    full["funding_covered"] = cov_flags
    full["real_funding_cost_bp"] = fund_bps
    full["funding_n_events"] = fund_ns
    full["year"] = pd.to_datetime(full["confirm_close_ms"], unit="ms", utc=True).dt.year

    keep_cols = [
        "trade_id", "symbol", "pool", "scenario", "exit_arm", "path_mode", "kind", "group_id",
        "split", "year", "side", "confirm_close_ms", "entry_ms", "exit_ms", "hold_h",
        "entry", "stop", "risk", "exit_price", "reason", "ambiguous", "end_censored", "gap_censored",
        "gross_r", "fee_r", "net_r", "net_notional_bp", "peak_r",
        "funding_covered", "real_funding_cost_bp", "funding_n_events", "line_id",
    ]
    return {
        "symbol": sym,
        "results": full[[c for c in keep_cols if c in full.columns]],
        "skipped_bad_tp": skipped_bad_tp,
        "skipped_no_bar": skipped_no_bar,
    }


def _worker_run_1h_symbol(task: tuple[str, str, float, int, dict[int, bool], pd.DataFrame, pd.DataFrame]) -> dict[str, Any]:
    """Worker: 680-coin 1H survivor-bias-free sensitivity audit (signals only + OHLC/OLHC)."""
    sym, pool, tick, dec, btc_bull_by_4h, lines_sym, ev1_sym = task

    z1 = np.load(SHARED / "data_1h" / f"{sym}.npz")
    m1_keep = (z1["ts"] + lt.H1_MS) <= OOS_END_MS
    ts1 = z1["ts"][m1_keep]
    if len(ts1) < 24:
        return {"symbol": sym, "results": pd.DataFrame(), "s1_open_gap_skipped": 0}
    o1, h1, l1, c1 = lt.snap_ohlc_to_tick(
        z1["open"][m1_keep], z1["high"][m1_keep], z1["low"][m1_keep], z1["close"][m1_keep], tick, dec,
    )

    z4 = np.load(SHARED / "data_4h" / f"{sym}.npz")
    m4_keep = (z4["ts"] + lt.H4_MS) <= OOS_END_MS
    ts4 = z4["ts"][m4_keep]
    _o4, h4, l4, c4 = lt.snap_ohlc_to_tick(
        z4["open"][m4_keep], z4["high"][m4_keep], z4["low"][m4_keep], z4["close"][m4_keep], tick, dec,
    )

    e20_1h = lt.compute_segmented_ema(ts1, c1, lt.H1_MS, 20)
    e50_1h = lt.compute_segmented_ema(ts1, c1, lt.H1_MS, 50)
    h1_bull = e20_1h > e50_1h
    cloud_1h = np.where(h1_bull, 1.0, -1.0)
    atr4 = lt.compute_segmented_pine_atr(ts4, h4, l4, c4, lt.H4_MS, length=14)

    cm1 = ts1 + lt.H1_MS
    brk1 = np.flatnonzero(np.diff(ts1) != lt.H1_MS) + 1
    blk1 = np.zeros(len(ts1), dtype=np.int64)
    blk1[brk1] = 1
    blk1 = np.cumsum(blk1)
    idx1_by_close = {int(t): i for i, t in enumerate(cm1)}
    idx1_by_open = {int(t): i for i, t in enumerate(ts1)}

    l3_sigs = _extract_l3_signals_for_symbol(sym, pool, ev1_sym, ts1, c1, h1_bull, btc_bull_by_4h, tick, dec)
    s1_sigs, _ = _extract_s1_signals_for_symbol(sym, pool, lines_sym, ts4, h4, c4, atr4, tick, dec)

    out_parts: list[pd.DataFrame] = []
    s1_open_gap_skipped = 0

    # L3 on 1H: close-market execution_minutes=60
    l3_rows = []
    for k, s in enumerate(l3_sigs):
        j1 = idx1_by_close.get(int(s["confirm_close_ms"]))
        if j1 is None or j1 + 1 >= len(ts1) or blk1[j1 + 1] != blk1[j1]:
            continue
        px = float(c1[j1])
        stop = float(s["stop"])
        risk = px - stop
        if risk < tick * (1.0 - 1e-7):
            continue
        l3_rows.append({**s, "trade_id": f"h1_l3_{sym}_{k:04d}", "entry": px, "risk": risk, "entry_i": j1, "block": int(blk1[j1])})
    if l3_rows:
        l3_df = pd.DataFrame(l3_rows)
        for arm_name, max_h in (("L3_h1_cloud_240h", 240), ("L3_h1_cloud_2400h", 2400)):
            res = _run_nautilus_blocks(
                cm1, o1, h1, l1, c1, cloud_1h, blk1, l3_df,
                STRUCT_POLICY, tick, execution_minutes=60, entry_order_mode="market", max_hold_bars=max_h,
            )
            if not res.empty:
                res["exit_arm"] = arm_name
                res["path_mode"] = "NA_NO_TP"
                res = res.merge(l3_df[["trade_id", "symbol", "pool", "scenario", "split", "confirm_close_ms"]], on="trade_id", how="left")
                out_parts.append(res)

    # S1 on 1H: market_open on next 1H bar (keeping stop & target computed from confirm_close)
    s1_rows = []
    for k, s in enumerate(s1_sigs):
        j_next = idx1_by_open.get(int(s["confirm_close_ms"]))
        if j_next is None:
            continue
        px_open = float(o1[j_next])
        stop = float(s["stop"])
        tp = float(s["target_price"])
        # If next 1H open already gapped beyond stop or target, record skip (cannot bracket)
        if px_open >= stop - tick * (1.0 - 1e-7) or px_open <= tp + tick * (1.0 - 1e-7):
            s1_open_gap_skipped += 1
            continue
        s1_rows.append({
            **s,
            "trade_id": f"h1_s1_{sym}_{k:04d}",
            "entry": px_open,
            "risk": stop - px_open,
            "entry_i": j_next,
            "block": int(blk1[j_next]),
        })
    if s1_rows:
        s1_df = pd.DataFrame(s1_rows)
        for p_name, pol in (("OHLC", STATIC_POLICY_OHLC), ("OLHC", STATIC_POLICY_OLHC)):
            res = _run_nautilus_blocks(
                cm1, o1, h1, l1, c1, np.zeros(len(ts1), dtype=np.float64), blk1, s1_df,
                pol, tick, execution_minutes=60, entry_order_mode="market_open", max_hold_bars=336,
            )
            if not res.empty:
                res["exit_arm"] = "S1_tp5r_336h"
                res["path_mode"] = p_name
                res = res.merge(s1_df[["trade_id", "symbol", "pool", "scenario", "split", "confirm_close_ms"]], on="trade_id", how="left")
                out_parts.append(res)

    if not out_parts:
        return {"symbol": sym, "results": pd.DataFrame(), "s1_open_gap_skipped": s1_open_gap_skipped}
    full = pd.concat(out_parts, ignore_index=True)
    full["year"] = pd.to_datetime(full["confirm_close_ms"], unit="ms", utc=True).dt.year
    keep = [
        "trade_id", "symbol", "pool", "scenario", "exit_arm", "path_mode", "split", "year",
        "side", "confirm_close_ms", "entry_ms", "exit_ms", "hold_h", "entry", "stop", "risk",
        "exit_price", "reason", "ambiguous", "end_censored", "gap_censored", "gross_r", "fee_r", "net_r", "net_notional_bp",
    ]
    return {"symbol": sym, "results": full[[c for c in keep if c in full.columns]], "s1_open_gap_skipped": s1_open_gap_skipped}


def bootstrap_diff_ci(sig_vals: np.ndarray, ctrl_vals: np.ndarray, n_boot: int = 2000, seed: int = 20261124) -> tuple[float, float, float]:
    """Legacy i.i.d. bootstrap CI & one-sided p-value (retained for contrast against cluster-robust CI)."""
    if len(sig_vals) < 2 or len(ctrl_vals) < 2:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    s_idx = rng.integers(0, len(sig_vals), size=(n_boot, len(sig_vals)))
    c_idx = rng.integers(0, len(ctrl_vals), size=(n_boot, len(ctrl_vals)))
    diffs = sig_vals[s_idx].mean(axis=1) - ctrl_vals[c_idx].mean(axis=1)
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    p_one = float(np.mean(diffs <= 0.0))
    return round(float(lo), 4), round(float(hi), 4), round(p_one, 4)


def summarize_independent_trades(res_5m: pd.DataFrame) -> pd.DataFrame:
    """Produce Signal vs Control summary with paired Day- & Week-Clustered Bootstrap CIs."""
    rows: list[dict[str, Any]] = []
    subsets = [
        ("ALL_632", res_5m),
        ("ALTS_629_EX_MAJORS", res_5m[~res_5m["symbol"].isin(MAJORS)]),
        ("MAJORS_BTC_ETH_SOL", res_5m[res_5m["symbol"].isin(MAJORS)]),
    ]
    for sub_name, sub_df in subsets:
        for split_name, sp_df in (("FULL", sub_df), ("IS", sub_df[sub_df["split"] == "IS"]), ("OOS", sub_df[sub_df["split"] == "OOS"])):
            for (scen, arm, path_m), g in sp_df.groupby(["scenario", "exit_arm", "path_mode"], sort=True):
                sig = g[g["kind"] == "signal"]
                if sig.empty:
                    continue
                cu = g[g["kind"] == "control_uncond"]
                cb = g[g["kind"] == "control_btc_bull"]

                s_r = sig["net_r"].to_numpy(float)
                s_bp = sig["net_notional_bp"].to_numpy(float)
                cu_r = cu["net_r"].to_numpy(float)
                cb_r = cb["net_r"].to_numpy(float)

                wins = s_r[s_r > 0]
                losses = -s_r[s_r <= 0]
                pf = float(wins.sum() / losses.sum()) if len(losses) and losses.sum() > 0 else float("inf")
                payoff = float(wins.mean() / losses.mean()) if len(wins) and len(losses) and losses.mean() > 0 else float("nan")

                ci_u_lo, ci_u_hi, p_u = bootstrap_diff_ci(s_r, cu_r) if len(cu_r) else (np.nan, np.nan, np.nan)
                ci_b_lo, ci_b_hi, p_b = bootstrap_diff_ci(s_r, cb_r) if len(cb_r) else (np.nan, np.nan, np.nan)

                day_u = lt.paired_cluster_bootstrap_diff_ci(sig, cu, cluster="day")
                wk_u = lt.paired_cluster_bootstrap_diff_ci(sig, cu, cluster="week")
                day_b = lt.paired_cluster_bootstrap_diff_ci(sig, cb, cluster="day")
                wk_b = lt.paired_cluster_bootstrap_diff_ci(sig, cb, cluster="week")

                rows.append({
                    "subset": sub_name,
                    "split": split_name,
                    "scenario": scen,
                    "exit_arm": arm,
                    "path_mode": path_m,
                    "n_sig": len(sig),
                    "n_signal_days": day_u["n_clusters"],
                    "n_signal_weeks": wk_u["n_clusters"],
                    "n_ctrl_uncond": len(cu),
                    "n_ctrl_btc_bull": len(cb),
                    "win_pct": round(float((s_r > 0).mean() * 100.0), 2),
                    "payoff_r": round(payoff, 3) if math.isfinite(payoff) else np.nan,
                    "pf": round(pf, 3) if math.isfinite(pf) else np.nan,
                    "mean_net_r": round(float(s_r.mean()), 4),
                    "median_net_r": round(float(np.median(s_r)), 4),
                    "sum_net_r": round(float(s_r.sum()), 2),
                    "mean_net_bp": round(float(s_bp.mean()), 2),
                    "ctrl_uncond_mean_r": round(float(cu_r.mean()), 4) if len(cu_r) else np.nan,
                    "excess_uncond_r": round(float(s_r.mean() - cu_r.mean()), 4) if len(cu_r) else np.nan,
                    "excess_uncond_day_eq_r": day_u["equal_cluster_mean"],
                    "excess_uncond_day_ci95_lo": day_u["ci95_lo"],
                    "excess_uncond_day_ci95_hi": day_u["ci95_hi"],
                    "excess_uncond_day_p": day_u["p_one_sided"],
                    "excess_uncond_wk_ci95_lo": wk_u["ci95_lo"],
                    "excess_uncond_wk_ci95_hi": wk_u["ci95_hi"],
                    "excess_uncond_wk_p": wk_u["p_one_sided"],
                    "excess_uncond_iid_ci95_lo": ci_u_lo,
                    "excess_uncond_iid_ci95_hi": ci_u_hi,
                    "excess_uncond_iid_p": p_u,
                    "ctrl_btcbull_mean_r": round(float(cb_r.mean()), 4) if len(cb_r) else np.nan,
                    "excess_btcbull_r": round(float(s_r.mean() - cb_r.mean()), 4) if len(cb_r) else np.nan,
                    "excess_btcbull_day_eq_r": day_b["equal_cluster_mean"],
                    "excess_btcbull_day_ci95_lo": day_b["ci95_lo"],
                    "excess_btcbull_day_ci95_hi": day_b["ci95_hi"],
                    "excess_btcbull_day_p": day_b["p_one_sided"],
                    "excess_btcbull_wk_ci95_lo": wk_b["ci95_lo"],
                    "excess_btcbull_wk_ci95_hi": wk_b["ci95_hi"],
                    "excess_btcbull_wk_p": wk_b["p_one_sided"],
                    "excess_btcbull_iid_ci95_lo": ci_b_lo,
                    "excess_btcbull_iid_ci95_hi": ci_b_hi,
                    "excess_btcbull_iid_p": p_b,
                    "ambiguous_n": int(sig["ambiguous"].sum()),
                    "end_censored_n": int(sig["end_censored"].sum()),
                    "gap_censored_n": int(sig["gap_censored"].sum()) if "gap_censored" in sig.columns else 0,
                    "mean_hold_h": round(float(sig["hold_h"].mean()), 1),
                })
    return pd.DataFrame(rows)


def main() -> int:
    t0 = time.time()
    workers = min(9, os.cpu_count() or 4)
    print(f"=== Phase 1: Full-Market L3 + S1 Backtest & Audit (workers={workers}) ===", flush=True)

    manifest = pd.read_csv(SHARED / "universe_manifest.csv")
    funding_cov = json.loads((SHARED / "funding_coverage.json").read_text())
    btc4 = pd.read_parquet(SHARED / "btc_regime_4h.parquet")
    btc_bull_by_4h = {
        int(r.confirmed_ms): bool(r.btc_4h_bull)
        for r in btc4.itertuples(index=False)
        if pd.notna(r.btc_4h_bull)
    }

    lines_all = pd.read_parquet(SHARED / "v19_lines_all680.parquet")
    ev1_all = pd.read_parquet(SHARED / "v19_events_1h_all680.parquet")
    lines_by_sym = {s: g for s, g in lines_all.groupby("symbol")}
    ev1_by_sym = {s: g for s, g in ev1_all.groupby("symbol")}

    # ------------------------------------------------------------------
    # 1. Primary 632-coin 5m NautilusTrader 1.231.0 execution
    # ------------------------------------------------------------------
    m632 = manifest[manifest["pool"] == "main632"].sort_values("symbol").reset_index(drop=True)
    base_seed = int(CFG["controls"]["seed"])
    empty_lines = lines_all.iloc[0:0]
    empty_ev1 = ev1_all.iloc[0:0]
    tasks_5m = [
        (
            str(r.symbol),
            float(r.tick),
            int(r.dec),
            base_seed + i,
            btc_bull_by_4h,
            lines_by_sym.get(str(r.symbol), empty_lines),
            ev1_by_sym.get(str(r.symbol), empty_ev1),
            funding_cov.get(str(r.symbol), []),
        )
        for i, r in enumerate(m632.itertuples(index=False))
    ]

    print("1. Running 632-coin 5m NautilusTrader 1.231.0 backtest (L3 240h/2400h + S1 OHLC/OLHC + 1:2 controls)...", flush=True)
    t_5m = time.time()
    parts_5m: list[pd.DataFrame] = []
    tot_bad_tp = 0
    tot_no_bar = 0
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_worker_run_5m_symbol, t) for t in tasks_5m]
        for done, fut in enumerate(as_completed(futs), start=1):
            out = fut.result()
            tot_bad_tp += out["skipped_bad_tp"]
            tot_no_bar += out["skipped_no_bar"]
            if isinstance(out["results"], pd.DataFrame) and not out["results"].empty:
                parts_5m.append(out["results"])
            if done % 80 == 0 or done == len(futs):
                print(f"   5m Nautilus progress: {done}/{len(futs)} ({time.time() - t_5m:.1f}s)", flush=True)

    res_5m = pd.concat(parts_5m, ignore_index=True)
    res_5m.to_parquet(HERE / "results_632_5m.parquet", index=False)
    print(f"   Completed 632-coin 5m Nautilus: {len(res_5m)} executions in {time.time() - t_5m:.1f}s (bad_tp={tot_bad_tp}, no_bar={tot_no_bar})", flush=True)

    ind_summary = summarize_independent_trades(res_5m)
    ind_summary.to_csv(HERE / "independent_summary_632_5m.csv", index=False)

    # ------------------------------------------------------------------
    # 2. Complete 680-coin 1H survivor-bias-free sensitivity audit
    # ------------------------------------------------------------------
    print("2. Running 680-coin 1H survivor-bias-free NautilusTrader sensitivity audit...", flush=True)
    t_1h = time.time()
    tasks_1h = [
        (
            str(r.symbol),
            str(r.pool),
            float(r.tick),
            int(r.dec),
            btc_bull_by_4h,
            lines_by_sym.get(str(r.symbol), empty_lines),
            ev1_by_sym.get(str(r.symbol), empty_ev1),
        )
        for r in manifest.itertuples(index=False)
    ]
    parts_1h: list[pd.DataFrame] = []
    tot_s1_gap_skip = 0
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_worker_run_1h_symbol, t) for t in tasks_1h]
        for done, fut in enumerate(as_completed(futs), start=1):
            out = fut.result()
            tot_s1_gap_skip += out["s1_open_gap_skipped"]
            if not out["results"].empty:
                parts_1h.append(out["results"])
            if done % 170 == 0 or done == len(futs):
                print(f"   1H 680-coin progress: {done}/{len(futs)} ({time.time() - t_1h:.1f}s)", flush=True)

    res_680_1h = pd.concat(parts_1h, ignore_index=True)
    res_680_1h.to_parquet(HERE / "results_680_1h.parquet", index=False)
    print(f"   Completed 680-coin 1H Nautilus: {len(res_680_1h)} signal executions in {time.time() - t_1h:.1f}s (s1_open_gap_skipped={tot_s1_gap_skip})", flush=True)

    debias_rows = []
    for pool_grp_name, pool_set in [
        ("main632_1H", {"main632"}),
        ("delisted29_1H", {"delisted29"}),
        ("new2026_19_1H", {"new2026_19"}),
        ("ALL_680_1H", {"main632", "delisted29", "new2026_19"}),
    ]:
        sub = res_680_1h[res_680_1h["pool"].isin(pool_set)]
        for split_name, sp_df in (("FULL", sub), ("IS", sub[sub["split"] == "IS"]), ("OOS", sub[sub["split"] == "OOS"])):
            for (scen, arm, pm), g in sp_df.groupby(["scenario", "exit_arm", "path_mode"], sort=True):
                if g.empty:
                    continue
                r_arr = g["net_r"].to_numpy(float)
                bp_arr = g["net_notional_bp"].to_numpy(float)
                debias_rows.append({
                    "cohort": pool_grp_name,
                    "split": split_name,
                    "scenario": scen,
                    "exit_arm": arm,
                    "path_mode": pm,
                    "n_trades": len(g),
                    "n_symbols": int(g["symbol"].nunique()),
                    "win_pct": round(float((r_arr > 0).mean() * 100.0), 2),
                    "mean_net_r": round(float(r_arr.mean()), 4),
                    "sum_net_r": round(float(r_arr.sum()), 2),
                    "mean_net_bp": round(float(bp_arr.mean()), 2),
                    "ambiguous_n": int(g["ambiguous"].sum()),
                    "gap_censored_n": int(g["gap_censored"].sum()) if "gap_censored" in g.columns else 0,
                })
    debias_df = pd.DataFrame(debias_rows)
    debias_df.to_csv(HERE / "debias_680_vs_632_summary.csv", index=False)

    # ------------------------------------------------------------------
    # 3. Real historical funding audit (covered subset + extreme cases)
    # ------------------------------------------------------------------
    print("3. Auditing real historical funding settlement & extreme negative funding cases...", flush=True)
    sig_primary = res_5m[
        (res_5m["kind"] == "signal")
        & (
            ((res_5m["exit_arm"] == "L3_h1_cloud_240h") & (res_5m["path_mode"] == "NA_NO_TP"))
            | ((res_5m["exit_arm"] == "S1_tp5r_336h") & (res_5m["path_mode"] == "OHLC"))
        )
    ].copy()

    fund_rows = []
    for split_name, sp_df in (("FULL", sig_primary), ("IS", sig_primary[sig_primary["split"] == "IS"]), ("OOS", sig_primary[sig_primary["split"] == "OOS"])):
        for scen, g in sp_df.groupby("scenario"):
            cov = g[g["funding_covered"].astype(bool)]
            fbp = cov["real_funding_cost_bp"].to_numpy(float)
            risk_bp = (cov["risk"].to_numpy(float) / cov["entry"].to_numpy(float)) * 10000.0
            net_r_after_f = cov["net_r"].to_numpy(float) - fbp / np.maximum(risk_bp, 1.0)
            fund_rows.append({
                "split": split_name,
                "scenario": scen,
                "n_total": len(g),
                "n_covered": len(cov),
                "coverage_pct": round(len(cov) / max(len(g), 1) * 100.0, 1),
                "mean_real_fund_cost_bp": round(float(np.mean(fbp)), 2) if len(fbp) else np.nan,
                "median_real_fund_cost_bp": round(float(np.median(fbp)), 2) if len(fbp) else np.nan,
                "p90_real_fund_cost_bp": round(float(np.percentile(fbp, 90)), 2) if len(fbp) else np.nan,
                "p95_real_fund_cost_bp": round(float(np.percentile(fbp, 95)), 2) if len(fbp) else np.nan,
                "p99_real_fund_cost_bp": round(float(np.percentile(fbp, 99)), 2) if len(fbp) else np.nan,
                "max_real_fund_cost_bp": round(float(np.max(fbp)), 2) if len(fbp) else np.nan,
                "min_real_fund_cost_bp": round(float(np.min(fbp)), 2) if len(fbp) else np.nan,
                "covered_mean_net_r_before_fund": round(float(cov["net_r"].mean()), 4) if len(cov) else np.nan,
                "covered_mean_net_r_after_fund": round(float(net_r_after_f.mean()), 4) if len(cov) else np.nan,
                "covered_mean_bp_before_fund": round(float(cov["net_notional_bp"].mean()), 2) if len(cov) else np.nan,
                "covered_mean_bp_after_fund": round(float((cov["net_notional_bp"].to_numpy(float) - fbp).mean()), 2) if len(cov) else np.nan,
            })
    pd.DataFrame(fund_rows).to_csv(HERE / "funding_audit.csv", index=False)

    ext_cases = sig_primary[sig_primary["funding_covered"].astype(bool)].sort_values("real_funding_cost_bp", ascending=False).head(30)
    ext_cases[["trade_id", "symbol", "scenario", "split", "confirm_close_ms", "hold_h", "net_notional_bp", "real_funding_cost_bp", "funding_n_events", "net_r", "reason"]].to_csv(
        HERE / "funding_extreme_cases.csv", index=False,
    )

    # ------------------------------------------------------------------
    # 4. Portfolio Simulation (1.0%/1.2%/1.5% + Stress + Strict vs Legacy Margin + Hourly & 5m MTM)
    # ------------------------------------------------------------------
    print("4. Loading 1H prices for complete hourly MTM drawdown & running portfolio matrix...", flush=True)
    sig_l3_240 = res_5m[(res_5m["kind"] == "signal") & (res_5m["exit_arm"] == "L3_h1_cloud_240h")].copy()
    sig_l3_2400 = res_5m[(res_5m["kind"] == "signal") & (res_5m["exit_arm"] == "L3_h1_cloud_2400h")].copy()
    sig_s1_ohlc = res_5m[(res_5m["kind"] == "signal") & (res_5m["exit_arm"] == "S1_tp5r_336h") & (res_5m["path_mode"] == "OHLC")].copy()
    sig_s1_olhc = res_5m[(res_5m["kind"] == "signal") & (res_5m["exit_arm"] == "S1_tp5r_336h") & (res_5m["path_mode"] == "OLHC")].copy()

    combo_frozen_ohlc = pd.concat([sig_l3_240, sig_s1_ohlc], ignore_index=True)
    combo_frozen_olhc = pd.concat([sig_l3_240, sig_s1_olhc], ignore_index=True)
    combo_uncap_ohlc = pd.concat([sig_l3_2400, sig_s1_ohlc], ignore_index=True)

    # Build 1H price lookup for all traded symbols (strictly <= OOS_END_MS)
    needed_syms = sorted(combo_frozen_ohlc["symbol"].unique())
    px_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    for sym in needed_syms:
        z1 = np.load(SHARED / "data_1h" / f"{sym}.npz")
        keep = (z1["ts"] + lt.H1_MS) <= OOS_END_MS
        px_lookup[sym] = (
            (z1["ts"][keep] + lt.H1_MS).astype(np.int64),
            z1["low"][keep].astype(np.float64),
            z1["high"][keep].astype(np.float64),
            z1["close"][keep].astype(np.float64),
        )

    # Core portfolio grid across FULL / IS / OOS
    portfolio_configs: list[tuple[str, pd.DataFrame, dict[str, Any]]] = [
        ("L3S1_frozen_risk1.0%_strict", combo_frozen_ohlc, {"mode": "risk", "slots": 6, "long_risk_pct": 0.010, "short_risk_pct": 0.010, "max_slot_notional_x": 0.75, "leverage": 3.0, "enforce_margin_cap": True}),
        ("L3S1_frozen_risk1.2%_strict", combo_frozen_ohlc, {"mode": "risk", "slots": 6, "long_risk_pct": 0.012, "short_risk_pct": 0.012, "max_slot_notional_x": 0.75, "leverage": 3.0, "enforce_margin_cap": True}),
        ("L3S1_frozen_risk1.5%_strict", combo_frozen_ohlc, {"mode": "risk", "slots": 6, "long_risk_pct": 0.015, "short_risk_pct": 0.015, "max_slot_notional_x": 0.75, "leverage": 3.0, "enforce_margin_cap": True}),
        ("L3S1_frozen_risk1.0%_legacy", combo_frozen_ohlc, {"mode": "risk", "slots": 6, "long_risk_pct": 0.010, "short_risk_pct": 0.010, "max_slot_notional_x": 0.75, "leverage": 3.0, "enforce_margin_cap": False}),
        ("L3S1_frozen_risk1.2%_legacy", combo_frozen_ohlc, {"mode": "risk", "slots": 6, "long_risk_pct": 0.012, "short_risk_pct": 0.012, "max_slot_notional_x": 0.75, "leverage": 3.0, "enforce_margin_cap": False}),
        ("L3S1_frozen_risk1.5%_legacy", combo_frozen_ohlc, {"mode": "risk", "slots": 6, "long_risk_pct": 0.015, "short_risk_pct": 0.015, "max_slot_notional_x": 0.75, "leverage": 3.0, "enforce_margin_cap": False}),
        ("L3S1_frozen_OLHC_risk1.2%_strict", combo_frozen_olhc, {"mode": "risk", "slots": 6, "long_risk_pct": 0.012, "short_risk_pct": 0.012, "max_slot_notional_x": 0.75, "leverage": 3.0, "enforce_margin_cap": True}),
        ("L3S1_uncap2400_risk1.2%_strict", combo_uncap_ohlc, {"mode": "risk", "slots": 6, "long_risk_pct": 0.012, "short_risk_pct": 0.012, "max_slot_notional_x": 0.75, "leverage": 3.0, "enforce_margin_cap": True}),
        ("L3S1_asym_L1.2%_S0.6%_burst1_strict", combo_frozen_ohlc, {"mode": "risk", "slots": 6, "long_risk_pct": 0.012, "short_risk_pct": 0.006, "max_slot_notional_x": 0.60, "leverage": 3.0, "max_short_slots": 2, "burst_cap_per_4h": 1, "enforce_margin_cap": True}),
        ("L3_only_240h_risk1.2%_strict", sig_l3_240, {"mode": "risk", "slots": 6, "long_risk_pct": 0.012, "short_risk_pct": 0.0, "max_slot_notional_x": 0.75, "leverage": 3.0, "enforce_margin_cap": True}),
        ("S1_only_tp5r_risk1.2%_strict", sig_s1_ohlc, {"mode": "risk", "slots": 6, "long_risk_pct": 0.0, "short_risk_pct": 0.012, "max_slot_notional_x": 0.75, "leverage": 3.0, "enforce_margin_cap": True}),
        ("L3S1_fixed_6x3_strict", combo_frozen_ohlc, {"mode": "fixed_slot", "slots": 6, "leverage": 3.0, "enforce_margin_cap": True}),
        ("L3S1_fixed_3x3_strict", combo_frozen_ohlc, {"mode": "fixed_slot", "slots": 3, "leverage": 3.0, "enforce_margin_cap": True}),
    ]

    stress_profiles = [
        ("S0_okx_fee_only_0bp", {"mkt_slip_bp": 0.0, "long_fund_8h_bp": 0.0, "short_fund_8h_bp": 0.0, "use_real_funding": False}),
        ("S1_slip10bp_0fund", {"mkt_slip_bp": 10.0, "long_fund_8h_bp": 0.0, "short_fund_8h_bp": 0.0, "use_real_funding": False}),
        ("S2_slip15bp_consFund_L1_S0.5", {"mkt_slip_bp": 15.0, "long_fund_8h_bp": 1.0, "short_fund_8h_bp": 0.5, "use_real_funding": False}),
        ("S3_slip15bp_extFund_L3_S3", {"mkt_slip_bp": 15.0, "long_fund_8h_bp": 3.0, "short_fund_8h_bp": 3.0, "use_real_funding": False}),
        ("S4_slip10bp_shortSqueeze_L1_S5", {"mkt_slip_bp": 10.0, "long_fund_8h_bp": 1.0, "short_fund_8h_bp": 5.0, "use_real_funding": False}),
        ("S5_slip10bp_realFundingHybrid", {"mkt_slip_bp": 10.0, "long_fund_8h_bp": 0.0, "short_fund_8h_bp": 0.0, "use_real_funding": True}),
    ]

    split_windows = [
        ("FULL", IS_START_MS, OOS_END_MS),
        ("IS", IS_START_MS, OOS_START_MS),
        ("OOS", OOS_START_MS, OOS_END_MS),
    ]

    port_rows: list[dict[str, Any]] = []
    saved_curves: dict[str, pd.DataFrame] = {}
    mtm5m_targets: list[tuple[str, str, str, pd.DataFrame, dict[str, Any]]] = []

    for pname, pool_df, pkw in portfolio_configs:
        run_stresses = stress_profiles if pname in (
            "L3S1_frozen_risk1.0%_strict",
            "L3S1_frozen_risk1.2%_strict",
            "L3S1_frozen_risk1.5%_strict",
            "L3S1_asym_L1.2%_S0.6%_burst1_strict",
            "L3_only_240h_risk1.2%_strict",
            "S1_only_tp5r_risk1.2%_strict",
        ) else [stress_profiles[0], stress_profiles[1]]

        for sname, skw in run_stresses:
            dragged = lt.apply_friction_bp(pool_df, **skw)
            for sp_name, sp_t0, sp_t1 in split_windows:
                sub = dragged if sp_name == "FULL" else dragged[dragged["split"] == sp_name]
                summ, tdf = lt.sim_portfolio(sub, period_start_ms=sp_t0, period_end_ms=sp_t1, **pkw)
                need_curve = (
                    sp_name == "FULL"
                    and sname in ("S0_okx_fee_only_0bp", "S1_slip10bp_0fund", "S2_slip15bp_consFund_L1_S0.5")
                    and pname in ("L3S1_frozen_risk1.0%_strict", "L3S1_frozen_risk1.2%_strict", "L3S1_frozen_risk1.5%_strict", "L3S1_asym_L1.2%_S0.6%_burst1_strict")
                )
                mtm = lt.compute_hourly_mtm_dd(tdf, px_lookup, init_eq=1000.0, return_curve=need_curve)
                if need_curve and "curve" in mtm:
                    saved_curves[f"{pname}__{sname}"] = mtm.pop("curve")
                if (
                    pname in ("L3S1_frozen_risk1.0%_strict", "L3S1_frozen_risk1.2%_strict", "L3S1_frozen_risk1.5%_strict")
                    and sname == "S0_okx_fee_only_0bp"
                    and sp_name in ("FULL", "OOS")
                ):
                    mtm5m_targets.append((pname, sname, sp_name, tdf, mtm))
                row = {
                    "portfolio": pname,
                    "stress": sname,
                    "split": sp_name,
                    **{k: v for k, v in summ.items() if k != "yearly"},
                    **mtm,
                    "pass_dd_35_close": bool(mtm["mtm_close_dd_pct"] <= 35.0),
                    "pass_dd_35_worst": bool(mtm["mtm_worst_dd_pct"] <= 35.0),
                    "yearly_json": json.dumps(summ["yearly"], sort_keys=True),
                }
                port_rows.append(row)

    # Exact 5m MTM cross-check for the 3 headline strict equal-risk tiers (FULL & OOS)
    mtm5m_audit: list[dict[str, Any]] = []
    if mtm5m_targets:
        syms_5m_need = sorted({s for _, _, _, tdf, _ in mtm5m_targets if not tdf.empty for s in tdf["symbol"].unique()})
        px5_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
        for sym in syms_5m_need:
            z5 = np.load(SHARED / "data_5m" / f"{sym}.npz")
            keep = (z5["ts"] + lt.M5_MS) <= OOS_END_MS
            px5_lookup[sym] = (
                (z5["ts"][keep] + lt.M5_MS).astype(np.int64),
                z5["low"][keep].astype(np.float64),
                z5["high"][keep].astype(np.float64),
                z5["close"][keep].astype(np.float64),
            )
        for pname, sname, sp_name, tdf, mtm1h in mtm5m_targets:
            m5 = lt.compute_5m_mtm_dd(tdf, px5_lookup, init_eq=1000.0)
            mtm5m_audit.append({
                "portfolio": pname,
                "stress": sname,
                "split": sp_name,
                "mtm1h_close_dd_pct": mtm1h["mtm_close_dd_pct"],
                "mtm1h_worst_dd_pct": mtm1h["mtm_worst_dd_pct"],
                **m5,
            })

    port_df = pd.DataFrame(port_rows)
    port_df.to_csv(HERE / "portfolio_mtm_audit.csv", index=False)

    # Save hourly equity curves (downsampled to 6h for lightweight plotting)
    curve_dir = HERE / "curves"
    curve_dir.mkdir(exist_ok=True)
    for cname, cdf in saved_curves.items():
        cdf.iloc[::6].to_parquet(curve_dir / f"{cname}.parquet", index=False)

    # ------------------------------------------------------------------
    # 5. Yearly attribution (2020-2026, splitting 2025 into 2025H1 IS & 2025H2 OOS)
    # ------------------------------------------------------------------
    print("5. Building yearly & half-year attribution table...", flush=True)
    sig_primary["period_bucket"] = np.where(
        (sig_primary["year"] == 2025) & (sig_primary["split"] == "IS"),
        "2025_H1_IS",
        np.where(
            (sig_primary["year"] == 2025) & (sig_primary["split"] == "OOS"),
            "2025_H2_OOS",
            sig_primary["year"].astype(str) + "_" + sig_primary["split"],
        ),
    )
    yr_rows = []
    for (pb, scen), g in sig_primary.groupby(["period_bucket", "scenario"], sort=True):
        r_arr = g["net_r"].to_numpy(float)
        bp_arr = g["net_notional_bp"].to_numpy(float)
        cov = g[g["funding_covered"].astype(bool)]
        yr_rows.append({
            "period_bucket": pb,
            "scenario": scen,
            "n_sig": len(g),
            "n_symbols": int(g["symbol"].nunique()),
            "win_pct": round(float((r_arr > 0).mean() * 100.0), 2),
            "mean_net_r": round(float(r_arr.mean()), 4),
            "sum_net_r": round(float(r_arr.sum()), 2),
            "mean_net_bp": round(float(bp_arr.mean()), 2),
            "mean_real_fund_bp_covered": round(float(cov["real_funding_cost_bp"].mean()), 2) if len(cov) else np.nan,
            "fund_cov_n": len(cov),
        })
    yr_df = pd.DataFrame(yr_rows)
    yr_df.to_csv(HERE / "yearly_attribution.csv", index=False)

    # Save concise top-level summary.json
    summary = {
        "experiment_id": CFG["experiment_id"],
        "elapsed_sec": round(time.time() - t0, 2),
        "executions_632_5m": len(res_5m),
        "executions_680_1h": len(res_680_1h),
        "s1_bad_tp_skipped_5m": tot_bad_tp,
        "no_bar_skipped_5m": tot_no_bar,
        "s1_open_gap_skipped_1h": tot_s1_gap_skip,
        "independent_all632_key": ind_summary[
            (ind_summary["subset"] == "ALL_632")
            & (ind_summary["exit_arm"].isin(["L3_h1_cloud_240h", "S1_tp5r_336h"]))
        ].to_dict("records"),
        "debias_680_key": debias_df[
            (debias_df["exit_arm"].isin(["L3_h1_cloud_240h", "S1_tp5r_336h"]))
            & (debias_df["path_mode"].isin(["NA_NO_TP", "OHLC"]))
        ].to_dict("records"),
        "funding_audit": fund_rows,
        "mtm_5m_vs_1h_audit": mtm5m_audit,
        "portfolio_headline_strict": port_df[
            (port_df["portfolio"].isin([
                "L3S1_frozen_risk1.0%_strict",
                "L3S1_frozen_risk1.2%_strict",
                "L3S1_frozen_risk1.5%_strict",
                "L3S1_frozen_risk1.2%_legacy",
                "L3S1_asym_L1.2%_S0.6%_burst1_strict",
            ]))
            & (port_df["stress"].isin(["S0_okx_fee_only_0bp", "S1_slip10bp_0fund", "S2_slip15bp_consFund_L1_S0.5"]))
        ].to_dict("records"),
    }
    (HERE / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"\n=== Phase 1 Complete in {time.time() - t0:.1f}s! ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

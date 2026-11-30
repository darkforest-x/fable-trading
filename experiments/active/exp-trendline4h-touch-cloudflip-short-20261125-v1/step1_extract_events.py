"""Step 1 (PURE CAUSAL EVENT EXTRACTION — ZERO P&L COMPUTATION):
Scans all 5,792 V1.9 4H-trendline 1H-touch events across 632 crypto perpetuals (2020-03 ~ 2026-10-27),
synthesizes contiguous 15m and 1H bars from clean 5m archives, computes segmented SPIKE V1.9 EMA20/50
clouds, and extracts right-side green->red cloud-flip short entries after touch rejection (within 36h,
invalidated immediately if any 1H close breaks above the 4H resistance line).

Also builds TWO strict within-split (IS/OOS never crossed) 1:2 matched benchmarks per signal:
  1. random_ctrl:     same symbol, same split, within +-30d (ex signal +-48h), identical risk_pct stop.
  2. cloudflip_ctrl:  same symbol, same split, within +-60d (ex signal +-48h), at a plain green->red
                      cloud flip on the SAME timeframe WITHOUT a preceding 4H trendline touch,
                      identical risk_pct stop (isolates whether the 4H trendline adds real alpha).

Run with:
  /Users/zhangzc/.local/bin/nautilus-python \
    experiments/active/exp-trendline4h-touch-cloudflip-short-20261125-v1/step1_extract_events.py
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

import lib_trendline as lt

CFG = json.loads((HERE / "config.json").read_text())
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
OOS_END_MS = int(CFG["splits"]["oos_end_ms"])
MAX_WAIT_H = int(CFG["signal_definition"]["max_wait_hours"])
STOP_BUF = float(CFG["signal_definition"]["stop_buffer_pct"])
MIN_RISK = float(CFG["signal_definition"]["risk_pct_bounds"][0])
MAX_RISK = float(CFG["signal_definition"]["risk_pct_bounds"][1])

M5_MS = 300_000
M15_MS = 900_000
H1_MS = 3_600_000
H4_MS = 4 * H1_MS


def aggregate_contiguous_tf(
    ts5: np.ndarray,
    o5: np.ndarray,
    h5: np.ndarray,
    l5: np.ndarray,
    c5: np.ndarray,
    v5: np.ndarray,
    tf_ms: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build exact complete TF bars (15m or 1H) from clean 5m bars; drop incomplete buckets."""
    n_sub = tf_ms // M5_MS
    bkt = (ts5 // tf_ms) * tf_ms
    # Group consecutive identical buckets
    change = np.flatnonzero(np.diff(bkt) != 0) + 1
    starts = np.concatenate(([0], change))
    ends = np.concatenate((change, [len(ts5)]))
    counts = ends - starts
    # Complete bucket must have exactly n_sub 5m bars and span (n_sub-1)*M5_MS
    full_mask = (counts == n_sub) & ((ts5[ends - 1] - ts5[starts]) == (n_sub - 1) * M5_MS)
    f_starts = starts[full_mask]
    f_ends = ends[full_mask]
    m = len(f_starts)
    if m == 0:
        empty_i = np.empty(0, dtype=np.int64)
        empty_f = np.empty(0, dtype=np.float64)
        return empty_i, empty_f, empty_f, empty_f, empty_f, empty_f

    out_ts = bkt[f_starts].astype(np.int64)
    out_o = o5[f_starts].astype(np.float64)
    out_c = c5[f_ends - 1].astype(np.float64)
    # Vectorized reshape since all kept slices have exact length n_sub
    idx_grid = f_starts[:, None] + np.arange(n_sub, dtype=np.int64)[None, :]
    out_h = np.max(h5[idx_grid], axis=1).astype(np.float64)
    out_l = np.min(l5[idx_grid], axis=1).astype(np.float64)
    out_v = np.sum(v5[idx_grid], axis=1).astype(np.float64)
    return out_ts, out_o, out_h, out_l, out_c, out_v


def compute_segmented_ema20_50(ts: np.ndarray, close: np.ndarray, step_ms: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute exact EMA20, EMA50, and contiguous block id resetting strictly on any time gap."""
    n = len(ts)
    ema20 = np.full(n, np.nan, dtype=np.float64)
    ema50 = np.full(n, np.nan, dtype=np.float64)
    blk = np.zeros(n, dtype=np.int64)
    if n == 0:
        return ema20, ema50, blk

    breaks = np.flatnonzero(np.diff(ts) != step_ms) + 1
    blk[breaks] = 1
    blk = np.cumsum(blk)

    a20 = 2.0 / 21.0
    a50 = 2.0 / 51.0
    starts = np.concatenate(([0], breaks))
    ends = np.concatenate((breaks, [n]))
    for s, e in zip(starts, ends):
        if e - s < 50:
            continue
        e20 = float(close[s])
        e50 = float(close[s])
        for i in range(s, e):
            px = float(close[i])
            if i > s:
                e20 = a20 * px + (1.0 - a20) * e20
                e50 = a50 * px + (1.0 - a50) * e50
            if i - s >= 50:  # warm-up guard
                ema20[i] = e20
                ema50[i] = e50
    return ema20, ema50, blk


def _process_symbol(task: tuple[str, float, int, list[dict[str, Any]]]) -> dict[str, Any]:
    sym, tick, dec, touch_rows = task
    z5 = np.load(SHARED / "data_5m" / f"{sym}.npz")
    keep = (z5["ts"] + M5_MS) <= OOS_END_MS
    ts5 = z5["ts"][keep].astype(np.int64)
    if len(ts5) < 600:
        return {"signals": [], "controls": []}
    o5, h5, l5, c5 = lt.snap_ohlc_to_tick(
        z5["open"][keep], z5["high"][keep], z5["low"][keep], z5["close"][keep], tick, dec,
    )
    v5 = z5["volume"][keep].astype(np.float64)
    cm5 = ts5 + M5_MS
    idx5_by_cm = {int(t): i for i, t in enumerate(cm5)}

    # Build exact 15m and 1H series + segmented EMA20/50 clouds
    ts15, _o15, h15, l15, c15, _v15 = aggregate_contiguous_tf(ts5, o5, h5, l5, c5, v5, M15_MS)
    e20_15, e50_15, blk15 = compute_segmented_ema20_50(ts15, c15, M15_MS)
    cm15 = ts15 + M15_MS

    ts1h, _o1h, h1h, l1h, c1h, v1h = aggregate_contiguous_tf(ts5, o5, h5, l5, c5, v5, H1_MS)
    e20_1h, e50_1h, blk1h = compute_segmented_ema20_50(ts1h, c1h, H1_MS)
    cm1h = ts1h + H1_MS
    usd_vol_1h = c1h * v1h

    # Precompute 30d trailing median daily USD turnover on 1H (strictly causal)
    # Use rolling 24h sum -> 30d mean (720h), simple prefix sum on continuous or finite values
    usd_cs = np.concatenate(([0.0], np.cumsum(np.nan_to_num(usd_vol_1h, nan=0.0))))

    def _turnover_30d_daily(i1h: int) -> float:
        lo = max(0, i1h - 720)
        n_bars = i1h - lo
        if n_bars < 72:
            return float("nan")
        return float((usd_cs[i1h + 1] - usd_cs[lo]) / (n_bars / 24.0))

    # Precompute plain green->red flip indices for 15m and 1H (for matched cloudflip_ctrl)
    valid15 = np.isfinite(e20_15) & np.isfinite(e50_15)
    green15 = valid15 & (e20_15 > e50_15)
    red15 = valid15 & (e20_15 < e50_15) & (c15 < e20_15)
    flip15 = np.zeros(len(ts15), dtype=bool)
    if len(ts15) > 1:
        flip15[1:] = red15[1:] & green15[:-1] & (blk15[1:] == blk15[:-1])
    flip15_idx = np.flatnonzero(flip15)

    valid1h = np.isfinite(e20_1h) & np.isfinite(e50_1h)
    green1h = valid1h & (e20_1h > e50_1h)
    red1h = valid1h & (e20_1h < e50_1h) & (c1h < e20_1h)
    flip1h = np.zeros(len(ts1h), dtype=bool)
    if len(ts1h) > 1:
        flip1h[1:] = red1h[1:] & green1h[:-1] & (blk1h[1:] == blk1h[:-1])
    flip1h_idx = np.flatnonzero(flip1h)

    idx1h_by_cm = {int(t): i for i, t in enumerate(cm1h)}

    tf_packs = {
        "15m": (ts15, cm15, h15, l15, c15, e20_15, e50_15, blk15, green15, red15, flip15_idx, M15_MS),
        "1h": (ts1h, cm1h, h1h, l1h, c1h, e20_1h, e50_1h, blk1h, green1h, red1h, flip1h_idx, H1_MS),
    }

    signals_out: list[dict[str, Any]] = []
    # Track per-tf touch timestamps to exclude +-48h from controls
    touch_times_all = np.array([int(r["confirmed_ms"]) for r in touch_rows], dtype=np.int64)

    for tf_name, pack in tf_packs.items():
        ts_tf, cm_tf, _h_tf, _l_tf, _c_tf, e20_tf, e50_tf, blk_tf, green_tf, red_tf, _fl_idx, _step_tf = pack
        if len(ts_tf) < 60:
            continue
        last_entry_ms = -1

        for tr in sorted(touch_rows, key=lambda x: int(x["confirmed_ms"])):
            t_open = int(tr["candle_ms"])
            t_conf = int(tr["confirmed_ms"])
            if t_conf < IS_START_MS or t_conf >= OOS_END_MS:
                continue
            a_ms, a_px = int(tr["a_ms"]), float(tr["a_price"])
            b_ms, b_px = int(tr["b_ms"]), float(tr["b_price"])
            if a_ms >= b_ms:
                continue
            slope = (b_px - a_px) / float(b_ms - a_ms)

            # Locate TF bar at touch confirmation
            j0 = int(np.searchsorted(cm_tf, t_conf, side="left"))
            if j0 >= len(cm_tf) or int(cm_tf[j0]) != t_conf:
                continue
            if not np.isfinite(e20_tf[j0]) or not np.isfinite(e50_tf[j0]):
                continue
            was_green = bool(green_tf[j0])
            # Also check if green within prior 2 bars (in case touch bar itself started turning)
            was_green_near = was_green or (j0 > 0 and blk_tf[j0] == blk_tf[j0 - 1] and bool(green_tf[j0 - 1]))
            if not was_green_near:
                continue

            # Walk forward up to MAX_WAIT_H looking for first green->red flip WITHOUT 1H close break above line
            end_wait_ms = min(t_conf + MAX_WAIT_H * H1_MS, OOS_END_MS - H1_MS)
            broken = False
            seen_green = was_green
            flip_j = -1

            # Track 1H bar index for line-break check
            h1_check_ms = t_conf + H1_MS
            for j in range(j0 + 1, len(cm_tf)):
                if blk_tf[j] != blk_tf[j0]:
                    break
                cur_cm = int(cm_tf[j])
                if cur_cm > end_wait_ms:
                    break
                # Check any completed 1H bars up to cur_cm for line breakout invalidation
                while h1_check_ms <= cur_cm:
                    ih = idx1h_by_cm.get(h1_check_ms)
                    if ih is not None:
                        t_bar_open = int(ts1h[ih])
                        lv = a_px + slope * float(t_bar_open - a_ms)
                        if lv > 0 and float(c1h[ih]) > lv:
                            broken = True
                            break
                    h1_check_ms += H1_MS
                if broken:
                    break

                if green_tf[j]:
                    seen_green = True
                if seen_green and red_tf[j]:
                    flip_j = j
                    break

            if broken or flip_j < 0:
                continue

            entry_ms = int(cm_tf[flip_j])
            # Avoid overlapping duplicate entries on same symbol+tf within 24h
            if last_entry_ms > 0 and entry_ms - last_entry_ms < 24 * H1_MS:
                continue
            # Ensure IS/OOS boundary integrity: signal split defined by entry_ms
            if entry_ms < IS_START_MS or entry_ms >= OOS_END_MS - 4 * H1_MS:
                continue
            ei5 = idx5_by_cm.get(entry_ms)
            if ei5 is None or ei5 + 2 >= len(ts5):
                continue

            # Exact 5m swing high from touch candle open through flip confirmation close
            i5_start = int(np.searchsorted(ts5, t_open, side="left"))
            if i5_start > ei5:
                continue
            swing_hi = float(np.max(h5[i5_start: ei5 + 1]))
            entry_px = float(c5[ei5])
            if entry_px <= 2.0 * tick or swing_hi <= entry_px:
                continue
            stop_px = lt.align_tick(swing_hi * (1.0 + STOP_BUF), tick, dec, "ceil")
            risk = stop_px - entry_px
            risk_pct = risk / entry_px
            if risk < tick * (1.0 - 1e-7) or risk_pct < MIN_RISK or risk_pct > MAX_RISK:
                continue

            # Causal features at touch / flip
            wait_h = (entry_ms - t_conf) / float(H1_MS)
            ih_touch = idx1h_by_cm.get(t_conf)
            ih_flip = idx1h_by_cm.get((entry_ms // H1_MS) * H1_MS)
            pre_pump_24h = float("nan")
            pre_pump_72h = float("nan")
            turn_30d = float("nan")
            if ih_touch is not None:
                if ih_touch >= 24 and (ts1h[ih_touch] - ts1h[ih_touch - 24]) == 24 * H1_MS and c1h[ih_touch - 24] > 0:
                    pre_pump_24h = (float(tr["high"]) / float(c1h[ih_touch - 24]) - 1.0) * 100.0
                if ih_touch >= 72 and (ts1h[ih_touch] - ts1h[ih_touch - 72]) == 72 * H1_MS and c1h[ih_touch - 72] > 0:
                    pre_pump_72h = (float(tr["high"]) / float(c1h[ih_touch - 72]) - 1.0) * 100.0
            if ih_flip is not None:
                turn_30d = _turnover_30d_daily(ih_flip)

            # Check touch upper wick rejection & whether 1H cloud is also already weakening
            touch_lv = float(tr["level"])
            touch_wick_reject_pct = (float(tr["high"]) - float(tr["close"])) / max(float(tr["high"]), 1e-9) * 100.0
            dist_from_line_pct = (swing_hi / max(touch_lv, 1e-9) - 1.0) * 100.0
            h1_is_red_at_flip = 0
            if ih_flip is not None and np.isfinite(e20_1h[ih_flip]) and np.isfinite(e50_1h[ih_flip]):
                h1_is_red_at_flip = int(e20_1h[ih_flip] < e50_1h[ih_flip])

            # Number of 15m/1H retest bars within 1.5% of swing_hi before flip
            hi_slice = h5[i5_start: ei5 + 1]
            near_top_bars_5m = int(np.sum(hi_slice >= swing_hi * 0.99))

            last_entry_ms = entry_ms
            sp_name = "IS" if entry_ms < OOS_START_MS else "OOS"
            signals_out.append({
                "signal_id": f"{tf_name}_{sym}_{entry_ms}",
                "tf": tf_name,
                "symbol": sym,
                "split": sp_name,
                "touch_event_id": str(tr["event_id"]),
                "touch_candle_ms": t_open,
                "touch_confirm_ms": t_conf,
                "entry_ms": entry_ms,
                "entry_i5": ei5,
                "entry_px": entry_px,
                "swing_hi": swing_hi,
                "stop_px": stop_px,
                "risk": risk,
                "risk_pct": round(risk_pct * 100.0, 4),
                "wait_h": round(wait_h, 2),
                "was_green_at_touch": int(was_green),
                "h1_is_red_at_flip": h1_is_red_at_flip,
                "pre_pump_24h_pct": round(pre_pump_24h, 2) if math.isfinite(pre_pump_24h) else float("nan"),
                "pre_pump_72h_pct": round(pre_pump_72h, 2) if math.isfinite(pre_pump_72h) else float("nan"),
                "touch_wick_reject_pct": round(touch_wick_reject_pct, 2),
                "dist_from_line_pct": round(dist_from_line_pct, 2),
                "near_top_bars_5m": near_top_bars_5m,
                "turnover_30d_usd": round(turn_30d, 1) if math.isfinite(turn_30d) else float("nan"),
            })

    # Build 1:2 matched controls (random_ctrl & cloudflip_ctrl) strictly within same symbol & split
    controls_out: list[dict[str, Any]] = []
    if signals_out:
        rng = np.random.default_rng(abs(hash(sym)) % (2**32))
        day30_ms = 30 * 24 * H1_MS
        day60_ms = 60 * 24 * H1_MS
        excl_ms = 48 * H1_MS

        # Pre-index valid 1H-aligned 5m timestamps for random_ctrl
        valid_cm_by_tf = {
            "15m": cm15[np.isfinite(e20_15) & np.isfinite(e50_15)],
            "1h": cm1h[np.isfinite(e20_1h) & np.isfinite(e50_1h)],
        }
        flip_cm_by_tf = {
            "15m": cm15[flip15_idx],
            "1h": cm1h[flip1h_idx],
        }

        for sig in signals_out:
            tf_name = sig["tf"]
            sp_name = sig["split"]
            s_ms = int(sig["entry_ms"])
            r_frac = float(sig["risk_pct"]) / 100.0
            sp_lo = IS_START_MS if sp_name == "IS" else OOS_START_MS
            sp_hi = (OOS_START_MS - 4 * H1_MS) if sp_name == "IS" else (OOS_END_MS - 4 * H1_MS)

            for ctrl_kind, pool_cm, win_ms in [
                ("random_ctrl", valid_cm_by_tf[tf_name], day30_ms),
                ("cloudflip_ctrl", flip_cm_by_tf[tf_name], day60_ms),
            ]:
                lo_t = max(sp_lo, s_ms - win_ms)
                hi_t = min(sp_hi, s_ms + win_ms)
                cands = pool_cm[(pool_cm >= lo_t) & (pool_cm <= hi_t)]
                if len(cands) == 0:
                    continue
                # Exclude +-48h around any touch or this signal
                if len(touch_times_all):
                    # Vectorized exclusion
                    d_sig = np.abs(cands - s_ms)
                    ok = d_sig >= excl_ms
                    cands = cands[ok]
                    if len(cands) and len(touch_times_all) < 500:
                        d_tr = np.min(np.abs(cands[:, None] - touch_times_all[None, :]), axis=1)
                        cands = cands[d_tr >= excl_ms]
                if len(cands) == 0:
                    continue
                picks = rng.choice(cands, size=min(2, len(cands)), replace=False)
                for p_i, c_ms in enumerate(picks):
                    ci5 = idx5_by_cm.get(int(c_ms))
                    if ci5 is None or ci5 + 2 >= len(ts5):
                        continue
                    c_px = float(c5[ci5])
                    if c_px <= 2.0 * tick:
                        continue
                    c_stop = lt.align_tick(c_px * (1.0 + r_frac), tick, dec, "ceil")
                    c_risk = c_stop - c_px
                    if c_risk < tick * (1.0 - 1e-7):
                        continue
                    controls_out.append({
                        "ctrl_id": f"{ctrl_kind}_{sig['signal_id']}_{p_i}",
                        "matched_signal_id": sig["signal_id"],
                        "kind": ctrl_kind,
                        "tf": tf_name,
                        "symbol": sym,
                        "split": sp_name,
                        "entry_ms": int(c_ms),
                        "entry_i5": ci5,
                        "entry_px": c_px,
                        "stop_px": c_stop,
                        "risk": c_risk,
                        "risk_pct": sig["risk_pct"],
                    })

    return {"signals": signals_out, "controls": controls_out}


def main() -> None:
    t0 = time.time()
    man = pd.read_csv(SHARED / "universe_manifest.csv").set_index("symbol")
    ev1 = pd.read_parquet(SHARED / "v19_events_1h_main632.parquet")
    touches = ev1[ev1["kind"] == "touch"].copy()
    print(f"Loaded {len(touches)} 1H-touch events across {touches['symbol'].nunique()} symbols.")

    tasks: list[tuple[str, float, int, list[dict[str, Any]]]] = []
    for sym, grp in touches.groupby("symbol"):
        if sym not in man.index:
            continue
        tick = float(man.loc[sym, "tick"])
        dec = int(man.loc[sym, "dec"])
        tasks.append((str(sym), tick, dec, grp.to_dict(orient="records")))

    all_sigs: list[dict[str, Any]] = []
    all_ctrls: list[dict[str, Any]] = []
    n_workers = min(8, os.cpu_count() or 4)
    with ProcessPoolExecutor(max_workers=n_workers) as ex:
        futs = [ex.submit(_process_symbol, t) for t in tasks]
        for fut in as_completed(futs):
            res = fut.result()
            all_sigs.extend(res["signals"])
            all_ctrls.extend(res["controls"])

    sig_df = pd.DataFrame(all_sigs).sort_values(["tf", "entry_ms", "symbol"]).reset_index(drop=True)
    ctrl_df = pd.DataFrame(all_ctrls).sort_values(["tf", "kind", "entry_ms", "symbol"]).reset_index(drop=True)

    # Enrich signals with strictly causal BTC 4H/1H regime + cross-sectional breadth at entry_ms
    btc1 = pd.read_parquet(SHARED / "btc_regime_1h.parquet").sort_values("confirmed_ms")
    bp4 = pd.read_parquet(SHARED / "breadth_4h_panel_main632.parquet").sort_values("confirmed_ms")

    # Align strictly backward (last closed 4H / 1H bar <= entry_ms)
    sig_df = sig_df.sort_values("entry_ms").reset_index(drop=True)
    sig_df = pd.merge_asof(
        sig_df,
        bp4[["confirmed_ms", "btc_4h_bull", "btc_trend_30d", "btc_ret_24h", "n_touch", "pct_lined_touch", "mkt_ret_24h"]].rename(
            columns={"confirmed_ms": "bp4_ms", "n_touch": "mkt_4h_touch_n", "pct_lined_touch": "mkt_4h_pct_lined_touch"},
        ),
        left_on="entry_ms", right_on="bp4_ms", direction="backward",
    )
    btc1_cols = [c for c in ["confirmed_ms", "btc_1h_bull", "btc_1h_close", "btc_1h_ema20", "btc_1h_ema50"] if c in btc1.columns]
    if "btc_1h_bull" not in btc1.columns and "btc_1h_ema20" in btc1.columns and "btc_1h_ema50" in btc1.columns:
        btc1["btc_1h_bull"] = (btc1["btc_1h_ema20"] > btc1["btc_1h_ema50"]).astype(int)
        btc1_cols.append("btc_1h_bull")
    if "btc_1h_bull" in btc1.columns:
        sig_df = pd.merge_asof(
            sig_df,
            btc1[["confirmed_ms", "btc_1h_bull"]].rename(columns={"confirmed_ms": "btc1_ms"}),
            left_on="entry_ms", right_on="btc1_ms", direction="backward",
        )
    else:
        sig_df["btc_1h_bull"] = np.nan

    # Count how many distinct coins had a 1H touch within [touch_confirm_ms - 4h, touch_confirm_ms] (strictly causal)
    t_all_sorted = np.sort(touches["confirmed_ms"].to_numpy(np.int64))
    touch_c_arr = sig_df["touch_confirm_ms"].to_numpy(np.int64)
    hi_i = np.searchsorted(t_all_sorted, touch_c_arr, side="right")
    lo_i = np.searchsorted(t_all_sorted, touch_c_arr - 4 * H1_MS, side="left")
    sig_df["cohort_1h_touch_4h_n"] = (hi_i - lo_i).astype(int)

    # Compute causal 30d turnover cross-sectional rank/quantile per quarter-month using trailing active snapshot
    # Simple causal flag: daily turnover >= $10M / $30M / $50M USD
    sig_df["turn_ge_10m"] = (sig_df["turnover_30d_usd"] >= 1e7).astype(int)
    sig_df["turn_ge_30m"] = (sig_df["turnover_30d_usd"] >= 3e7).astype(int)
    sig_df["turn_ge_50m"] = (sig_df["turnover_30d_usd"] >= 5e7).astype(int)

    sig_df.to_parquet(HERE / "candidates_signals.parquet", index=False)
    ctrl_df.to_parquet(HERE / "candidates_controls.parquet", index=False)

    print(f"\nDone Step 1 in {time.time() - t0:.2f}s.")
    print("Signal counts by tf & split:")
    print(sig_df.groupby(["tf", "split"]).agg(
        n_sig=("signal_id", "count"),
        n_syms=("symbol", "nunique"),
        med_wait_h=("wait_h", "median"),
        med_risk_pct=("risk_pct", "median"),
        med_pump24=("pre_pump_24h_pct", "median"),
    ).to_string())
    print("\nControl counts by tf, kind & split:")
    print(ctrl_df.groupby(["tf", "kind", "split"]).size().unstack(fill_value=0).to_string())


if __name__ == "__main__":
    main()

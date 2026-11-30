"""Step 2 (SINGLE-SHOT NAUTILUS 1.231.0 5m AUDIT + OKX POOL PROJECTION):
Evaluates the 4 locked univariate candidates from Step 1 (IS-ONLY) on ETHUSDT (+ BTC/SOL/MAJORS)
using NautilusTrader 1.231.0 native 5m execution (OKX Lv1 taker=5bp), exact 5m intrabar MTM DD,
dual-benchmark (unconditional & gate-conditioned) 1:5 random + 1:3 surge controls, OHLC vs OLHC,
0/10/15bp slippage stress, and OKX-listed crypto subset projection parity.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python \
    experiments/active/exp-trendline4h-r2-pulse-eth-checkup-20261125-v1/step2_nautilus_single_run.py
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
P2_DIR = ROOT / "experiments/active/exp-trendline4h-breadth-top-short-20261124-v1"
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(ROOT))

import lib_trendline as lt

from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

CFG = json.loads((HERE / "config.json").read_text())
LOCKED = json.loads((HERE / "locked_candidates.json").read_text())
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
OOS_END_MS = int(CFG["splits"]["oos_end_ms"])
MAKER_FEE = float(CFG["costs"]["maker_fee"])
TAKER_FEE = float(CFG["costs"]["taker_fee"])
MAJORS = ("ETHUSDT", "BTCUSDT", "SOLUSDT")

POLICY_5M = ExitPolicy(
    trail_arm_r=1e6,
    trail_atr_multiple=4.0,
    opposite_hour_exit=False,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)


def apply_cooldown(raw_mask: np.ndarray, cooldown_bars: int) -> np.ndarray:
    out = np.zeros(len(raw_mask), dtype=bool)
    next_allowed = 0
    for i in range(len(raw_mask)):
        if raw_mask[i] and i >= next_allowed:
            out[i] = True
            next_allowed = i + cooldown_bars
    return out


def build_causal_regime_map(panel: pd.DataFrame) -> pd.DataFrame:
    """Build strictly causal 4H regime table (btc_4h_bull, btc_trend_30d, eth_trend_30d) for FULL period."""
    z4 = np.load(SHARED / "data_4h" / "ETHUSDT.npz")
    cm4 = z4["ts"] + lt.H4_MS
    eth4_raw = pd.DataFrame({"confirmed_ms": cm4.astype(np.int64), "eth_close": z4["close"].astype(float)})
    t0, t1 = int(eth4_raw["confirmed_ms"].min()), int(eth4_raw["confirmed_ms"].max())
    grid = pd.DataFrame({"confirmed_ms": np.arange(t0, t1 + lt.H4_MS, lt.H4_MS, dtype=np.int64)})
    eth4 = grid.merge(eth4_raw, on="confirmed_ms", how="left")
    eth4["eth_trend_30d"] = eth4["eth_close"] / eth4["eth_close"].shift(180) - 1.0

    reg = panel[["confirmed_ms", "btc_4h_bull", "btc_trend_30d", "pct_lined_touch", "n_lined_coins", "n_touch"]].merge(
        eth4[["confirmed_ms", "eth_trend_30d"]], on="confirmed_ms", how="left",
    )
    return reg


def eval_gate_mask(df: pd.DataFrame, gate_id: str) -> np.ndarray:
    if gate_id == "G0_none":
        return np.ones(len(df), dtype=bool)
    if gate_id == "G1_btc_4h_bear":
        return (df["btc_4h_bull"].fillna(1).to_numpy(int) == 0)
    if gate_id == "G2_btc30d_le_15pct":
        return (df["btc_trend_30d"].fillna(99.0).to_numpy(float) <= 0.15)
    if gate_id == "G3_eth30d_le_15pct":
        return (df["eth_trend_30d"].fillna(99.0).to_numpy(float) <= 0.15)
    if gate_id == "G4_eth_weak_vs_btc":
        return (
            df["eth_trend_30d"].notna()
            & df["btc_trend_30d"].notna()
            & (df["eth_trend_30d"] < df["btc_trend_30d"])
        ).to_numpy(bool)
    raise ValueError(f"Unknown gate: {gate_id}")


def run_nautilus_5m_shorts(
    sym: str,
    tick: float,
    dec: int,
    specs: list[tuple[int, int, float]],
    intrabar_path: str = "OHLC",
) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
    """Run NautilusTrader 1.231.0 native 5m shorts once for all unique (event_ms, hold_h, sl_pct) specs."""
    z = np.load(SHARED / "data_5m" / f"{sym}.npz")
    keep = (z["ts"] + lt.M5_MS) <= OOS_END_MS
    ts = z["ts"][keep]
    o, h, l, c = lt.snap_ohlc_to_tick(
        z["open"][keep], z["high"][keep], z["low"][keep], z["close"][keep], tick, dec,
    )
    cm = ts + lt.M5_MS
    brk = np.flatnonzero(np.diff(ts) != lt.M5_MS) + 1
    blk = np.zeros(len(ts), dtype=np.int64)
    blk[brk] = 1
    blk = np.cumsum(blk)
    idx_by_close = {int(t): i for i, t in enumerate(cm)}

    entries_list: list[dict[str, Any]] = []
    for k, (ev_ms, hold_h, sl_pct) in enumerate(specs):
        ei = idx_by_close.get(int(ev_ms))
        if ei is None or ei + 1 >= len(ts) or blk[ei + 1] != blk[ei]:
            continue
        px = float(c[ei])
        if px <= 2.0 * tick:
            continue
        stop = lt.align_tick(px * (1.0 + sl_pct), tick, dec, "ceil")
        risk = stop - px
        if risk < tick * (1.0 - 1e-7):
            continue
        entries_list.append({
            "trade_id": f"r2c_{sym}_{k:05d}",
            "event_ms": int(ev_ms),
            "hold_h_cfg": int(hold_h),
            "sl_pct_cfg": float(sl_pct),
            "entry_i": int(ei),
            "block": int(blk[ei]),
            "side": -1,
            "entry": px,
            "stop": stop,
            "risk": risk,
            "end_i_req": int(ei) + int(hold_h) * 12,
        })

    edf = pd.DataFrame(entries_list)
    out_parts: list[pd.DataFrame] = []
    for blk_id, bg in edf.groupby("block"):
        blk_idx = np.flatnonzero(blk == blk_id)
        if len(blk_idx) < 2:
            continue
        blk_lo, blk_hi = int(blk_idx[0]), int(blk_idx[-1])
        bg = bg.copy()
        bg["end_i"] = np.minimum(blk_hi, bg["end_i_req"].to_numpy(np.int64))
        bg = bg[bg["entry_i"] < bg["end_i"]]
        if bg.empty:
            continue

        windows = lt.merge_trade_windows(bg)
        for w_lo, w_hi, w_df in windows:
            w_lo, w_hi = max(blk_lo, int(w_lo)), min(blk_hi, int(w_hi))
            if w_hi <= w_lo:
                continue
            sub_cm = cm[w_lo: w_hi + 1]
            frame = pd.DataFrame(
                {"open": o[w_lo: w_hi + 1], "high": h[w_lo: w_hi + 1], "low": l[w_lo: w_hi + 1], "close": c[w_lo: w_hi + 1]},
                index=pd.to_datetime(sub_cm, unit="ms", utc=True),
            )
            e_frame = pd.DataFrame({
                "trade_id": w_df["trade_id"].to_numpy(),
                "entry_i": w_df["entry_i"].to_numpy(np.int64) - w_lo,
                "side": w_df["side"].to_numpy(np.int64),
                "entry": w_df["entry"].to_numpy(float),
                "stop": w_df["stop"].to_numpy(float),
                "risk": w_df["risk"].to_numpy(float),
                "end_i": w_df["end_i"].to_numpy(np.int64) - w_lo,
            })
            res_rows, _, _ = run_native(
                frame,
                np.full(len(frame), np.nan, dtype=np.float64),
                np.zeros(len(frame), dtype=np.float64),
                e_frame,
                POLICY_5M,
                tick=tick,
                symbol="TKN",
                execution_minutes=5,
                entry_order_mode="market",
            )
            res_rows["entry_i_global"] = res_rows["entry_i"].to_numpy(np.int64) + w_lo
            res_rows["exit_i_global"] = res_rows["exit_i"].to_numpy(np.int64) + w_lo
            res_rows["entry_ms"] = sub_cm[res_rows["entry_i"].to_numpy(np.int64)].astype(np.int64)
            res_rows["exit_ms"] = sub_cm[res_rows["exit_i"].to_numpy(np.int64)].astype(np.int64)
            res_rows["hold_h_actual"] = (res_rows["exit_ms"] - res_rows["entry_ms"]) / float(lt.H1_MS)
            res_rows = res_rows.merge(
                w_df[["trade_id", "event_ms", "hold_h_cfg", "sl_pct_cfg"]],
                on="trade_id", how="left",
            )
            out_parts.append(res_rows)

    full = pd.concat(out_parts, ignore_index=True)
    # Exact net % return at 0 / 10 / 15 bp slippage (both entry & exit are market/stop taker fills)
    entry_px = full["entry"].to_numpy(float)
    exit_px = full["exit_price"].to_numpy(float)
    gross_pct = (entry_px - exit_px) / entry_px * 100.0
    fee_pct = (TAKER_FEE + TAKER_FEE * (exit_px / entry_px)) * 100.0
    full["ret_pct_0slip"] = gross_pct - fee_pct
    full["ret_pct_10slip"] = full["ret_pct_0slip"] - 0.20
    full["ret_pct_15slip"] = full["ret_pct_0slip"] - 0.30
    full["stop_hit"] = (full["reason"].to_numpy(int) == 1).astype(int)
    full["symbol"] = sym
    full["path_mode"] = intrabar_path
    return full, {"cm": cm, "high": h, "close": c}


def compute_exact_5m_mtm(
    trades_df: pd.DataFrame,
    bars: dict[str, np.ndarray],
    slip_bp: float = 0.0,
) -> dict[str, Any]:
    """Compute exact 5m bar-by-bar 1x compounding equity & intrabar worst MTM drawdown."""
    tdf = trades_df.sort_values("entry_ms").reset_index(drop=True)
    if tdf.empty:
        return {"final_u": 1000.0, "mtm_5m_close_dd_pct": 0.0, "mtm_5m_worst_dd_pct": 0.0, "worst_dd_utc": "", "curve": []}

    ret_col = "ret_pct_0slip" if slip_bp == 0.0 else ("ret_pct_10slip" if slip_bp == 10.0 else "ret_pct_15slip")
    slip_frac = slip_bp / 10000.0
    cm, high, close = bars["cm"], bars["high"], bars["close"]

    cur_eq = 1000.0
    peak_close = 1000.0
    peak_worst = 1000.0
    max_dd_close = 0.0
    max_dd_worst = 0.0
    worst_dt_ms = int(tdf["entry_ms"].iat[0])

    # Record event-point equity curve for plotting
    curve_pts: list[dict[str, Any]] = [{"ts_ms": int(tdf["entry_ms"].iat[0]), "eq_u": 1000.0, "dd_worst_pct": 0.0}]

    for row in tdf.itertuples(index=False):
        ei = int(row.entry_i_global)
        xi = int(row.exit_i_global)
        ep = float(row.entry)
        sp = float(row.stop)
        net_r = float(getattr(row, ret_col)) / 100.0

        # Active 5m bars strictly inside (ei, xi]
        if xi > ei:
            sl_slice = slice(ei + 1, xi + 1)
            h_seg = np.minimum(high[sl_slice], sp)
            c_seg = np.minimum(close[sl_slice], sp)
            # Mark-to-market equity including entry taker+slip and hypothetical exit taker+slip
            fee_in = TAKER_FEE + slip_frac
            pnl_w = (ep - h_seg) / ep - fee_in - (TAKER_FEE + slip_frac) * (h_seg / ep)
            pnl_c = (ep - c_seg) / ep - fee_in - (TAKER_FEE + slip_frac) * (c_seg / ep)
            # Final bar uses realized fill
            pnl_c[-1] = net_r
            # intrabar worst on exit bar cannot be worse than stop loss if stopped, already clamped by sp
            eq_w_seg = cur_eq * (1.0 + pnl_w)
            eq_c_seg = cur_eq * (1.0 + pnl_c)

            # Update close-based DD using prior peak (no intrabar lookahead)
            for j in range(len(eq_c_seg)):
                # Intrabar worst tested against peak_worst BEFORE bar close updates peak
                dd_w_j = (peak_worst - eq_w_seg[j]) / peak_worst * 100.0
                if dd_w_j > max_dd_worst:
                    max_dd_worst = float(dd_w_j)
                    worst_dt_ms = int(cm[ei + 1 + j])
                if eq_c_seg[j] > peak_close:
                    peak_close = float(eq_c_seg[j])
                if eq_c_seg[j] > peak_worst:
                    peak_worst = float(eq_c_seg[j])
                dd_c_j = (peak_close - eq_c_seg[j]) / peak_close * 100.0
                if dd_c_j > max_dd_close:
                    max_dd_close = float(dd_c_j)

        cur_eq = cur_eq * (1.0 + net_r)
        peak_close = max(peak_close, cur_eq)
        peak_worst = max(peak_worst, cur_eq)
        dd_now = (peak_worst - cur_eq) / peak_worst * 100.0
        curve_pts.append({
            "ts_ms": int(row.exit_ms),
            "eq_u": round(float(cur_eq), 2),
            "dd_worst_pct": round(float(dd_now), 2),
        })

    return {
        "final_u": round(float(cur_eq), 2),
        "mtm_5m_close_dd_pct": round(float(max_dd_close), 2),
        "mtm_5m_worst_dd_pct": round(float(max_dd_worst), 2),
        "worst_dd_utc": pd.to_datetime(worst_dt_ms, unit="ms", utc=True).strftime("%Y-%m-%d %H:%M UTC"),
        "curve": curve_pts,
    }


def boot_excess(sig: np.ndarray, ctrl: np.ndarray, seed: int = 20261125, n_boot: int = 3000) -> tuple[float, float, float, float]:
    if len(sig) < 2 or len(ctrl) < 2:
        return float("nan"), float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    s_idx = rng.integers(0, len(sig), size=(n_boot, len(sig)))
    c_idx = rng.integers(0, len(ctrl), size=(n_boot, len(ctrl)))
    diffs = sig[s_idx].mean(axis=1) - ctrl[c_idx].mean(axis=1)
    obs = float(sig.mean() - ctrl.mean())
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    p_one = float(np.mean(diffs <= 0.0))
    return round(obs, 3), round(float(lo), 3), round(float(hi), 3), round(p_one, 4)


def build_okx_subset_panel(main_panel: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Recompute exact V1.9 4H breadth panel restricted strictly to OKX-listed crypto USDT swaps."""
    man = pd.read_csv(SHARED / "universe_manifest.csv")
    m632 = set(man[man["pool"] == "main632"]["symbol"])

    okx_dir = ROOT / "data/crypto/market/okx_swap_1h_windows_20261109"
    okx_syms: set[str] = set()
    for fn in os.listdir(okx_dir):
        if fn.startswith("okx_") and fn.endswith("_USDT_SWAP_1H.csv"):
            base = fn[len("okx_"):-len("_USDT_SWAP_1H.csv")].upper()
            okx_syms.add(base + "USDT")
    okx_crypto_in_632 = sorted(okx_syms & m632)

    lines_df = pd.read_parquet(SHARED / "v19_lines_main632.parquet")
    ev4_df = pd.read_parquet(SHARED / "v19_events_4h_main632.parquet")

    # Helper to compute n_active, n_lined, n_touch for any symbol set
    def _panel_for_syms(sym_set: set[str]) -> pd.DataFrame:
        l_sub = lines_df[lines_df["symbol"].isin(sym_set)]
        e_sub = ev4_df[(ev4_df["symbol"].isin(sym_set)) & (ev4_df["is_touch"])]

        l_by_sym: dict[str, list[tuple[int, float, int, float, int, int, int]]] = {}
        for r in l_sub[["symbol", "a_ms", "a_price", "b_ms", "b_price", "known_ms", "retired_ms", "touch_until_ms"]].itertuples(index=False):
            l_by_sym.setdefault(r.symbol, []).append((
                int(r.a_ms), float(r.a_price), int(r.b_ms), float(r.b_price),
                int(r.known_ms), int(r.retired_ms), int(r.touch_until_ms),
            ))

        active_cnt: dict[int, int] = {}
        lined_cnt: dict[int, int] = {}
        for sym in sym_set:
            z4 = np.load(SHARED / "data_4h" / f"{sym}.npz")
            ts4 = z4["ts"].astype(np.int64)
            cm4 = ts4 + lt.H4_MS
            n4 = len(ts4)
            has_l = np.zeros(n4, dtype=bool)
            for a_ms, a_px, b_ms, b_px, k_ms, ret_ms, tu_ms in l_by_sym.get(sym, []):
                if a_ms >= b_ms:
                    continue
                slope = (b_px - a_px) / float(b_ms - a_ms)
                lim_ms = tu_ms if tu_ms > 0 else (ret_ms if ret_ms > 0 else -1)
                start_i = int(np.searchsorted(ts4, k_ms, side="left"))
                for i in range(start_i, n4):
                    t = int(ts4[i])
                    if i > start_i and t - int(ts4[i - 1]) != lt.H4_MS:
                        break
                    close_ms = t + lt.H4_MS
                    if lim_ms > 0 and close_ms > lim_ms:
                        break
                    lv = a_px + slope * float(t - a_ms)
                    if not np.isfinite(lv) or lv <= 0.0:
                        break
                    if ret_ms <= 0 or close_ms <= ret_ms:
                        has_l[i] = True
            for t_c, hl in zip(cm4, has_l):
                ti = int(t_c)
                active_cnt[ti] = active_cnt.get(ti, 0) + 1
                if hl:
                    lined_cnt[ti] = lined_cnt.get(ti, 0) + 1

        touch_cnt = e_sub.groupby("confirmed_ms")["symbol"].nunique().to_dict()
        out = pd.DataFrame({"confirmed_ms": main_panel["confirmed_ms"].to_numpy(np.int64)})
        out["n_active"] = [active_cnt.get(int(t), 0) for t in out["confirmed_ms"]]
        out["n_lined"] = [lined_cnt.get(int(t), 0) for t in out["confirmed_ms"]]
        out["n_touch"] = [int(touch_cnt.get(int(t), 0)) for t in out["confirmed_ms"]]
        out["pct_lined_touch"] = np.where(out["n_lined"] > 0, out["n_touch"] / out["n_lined"], np.nan)
        return out

    # Sanity check: verify exact formula parity on full main632 against shared breadth_4h_panel
    chk_full = _panel_for_syms(m632)
    max_lined_diff = int(np.max(np.abs(chk_full["n_lined"].to_numpy() - main_panel["n_lined_coins"].to_numpy())))
    max_touch_diff = int(np.max(np.abs(chk_full["n_touch"].to_numpy() - main_panel["n_touch"].to_numpy())))
    print(f"[OKX Parity Check] Recomputed main632 vs shared panel: max_lined_diff={max_lined_diff}, max_touch_diff={max_touch_diff}")

    okx_panel = _panel_for_syms(set(okx_crypto_in_632))
    # Compute correlation & ratio on study window where n_lined >= 15
    cm = okx_panel["confirmed_ms"].to_numpy(np.int64)
    in_win = (cm >= IS_START_MS) & (cm < OOS_END_MS) & (okx_panel["n_lined"] >= 15) & (main_panel["n_lined_coins"] >= 15)
    p_okx = okx_panel.loc[in_win, "pct_lined_touch"].to_numpy(float)
    p_bin = main_panel.loc[in_win, "pct_lined_touch"].to_numpy(float)
    corr = float(np.corrcoef(p_okx, p_bin)[0, 1])
    high_mask = p_bin >= 0.15
    ratio_high = float(np.median(p_okx[high_mask] / np.maximum(p_bin[high_mask], 1e-6))) if high_mask.any() else float("nan")

    # Trigger R2 pulse strictly on OKX subset (identical rule: pct_lined >= 0.20, >= 2x prev 24h mean, > prev1, 144h cooldown)
    vals = okx_panel["pct_lined_touch"].to_numpy(float)
    base_ok = (okx_panel["n_lined"].to_numpy(int) >= 15) & np.isfinite(vals)
    s = pd.Series(vals)
    prev6 = s.shift(1).rolling(6, min_periods=4).mean().to_numpy(float)
    prev1 = s.shift(1).to_numpy(float)
    raw_okx = base_ok & (vals >= 0.20) & np.isfinite(prev6) & (vals >= 2.0 * np.maximum(prev6, 1e-6)) & (vals > prev1)

    study_idx = np.flatnonzero((cm >= IS_START_MS) & (cm < OOS_END_MS))
    trig_okx = np.zeros(len(okx_panel), dtype=bool)
    trig_okx[study_idx] = apply_cooldown(raw_okx[study_idx], 36)  # 144h = 36 * 4h
    okx_panel["r2_trig_okx"] = trig_okx

    meta = {
        "okx_total_swap_files": len(okx_syms),
        "okx_crypto_intersect_main632": len(okx_crypto_in_632),
        "formula_parity_max_lined_diff": max_lined_diff,
        "formula_parity_max_touch_diff": max_touch_diff,
        "pct_lined_corr_okx_vs_bin632": round(corr, 4),
        "pct_lined_median_ratio_when_bin_ge15pct": round(ratio_high, 4),
        "okx_n_lined_median_2025_2026": int(okx_panel.loc[cm >= OOS_START_MS, "n_lined"].median()),
        "bin_n_lined_median_2025_2026": int(main_panel.loc[cm >= OOS_START_MS, "n_lined_coins"].median()),
        "okx_r2_triggers_total": int(trig_okx.sum()),
    }
    return okx_panel, meta


def main() -> None:
    t0 = time.time()
    man = pd.read_csv(SHARED / "universe_manifest.csv").set_index("symbol")
    panel = pd.read_parquet(SHARED / "breadth_4h_panel_main632.parquet")
    reg_df = build_causal_regime_map(panel)

    # Load exact Phase 2 R2 events (signals + 1:5 random + 1:3 surge controls) and enrich with causal regime
    ev_all = pd.read_csv(P2_DIR / "events_and_controls_632.csv")
    ev_r2 = ev_all[ev_all["rule_id"] == "R2_ratio_pulse"].copy()
    ev_r2 = ev_r2.merge(reg_df, left_on="event_ms", right_on="confirmed_ms", how="left")

    # Build OKX subset panel & independent OKX R2 triggers
    okx_panel, okx_meta = build_okx_subset_panel(panel)
    okx_trig_ms = okx_panel.loc[okx_panel["r2_trig_okx"], "confirmed_ms"].to_numpy(np.int64)
    bin_trig_ms = ev_r2.loc[ev_r2["kind"] == "signal", "event_ms"].to_numpy(np.int64)

    exact_match = int(sum(t in set(bin_trig_ms) for t in okx_trig_ms))
    near_4h_match = int(sum(np.any(np.abs(bin_trig_ms - t) <= lt.H4_MS) for t in okx_trig_ms))
    near_24h_match = int(sum(np.any(np.abs(bin_trig_ms - t) <= 24 * lt.H1_MS) for t in okx_trig_ms))
    bin_covered_4h = int(sum(np.any(np.abs(okx_trig_ms - t) <= lt.H4_MS) for t in bin_trig_ms))
    okx_meta.update({
        "bin_r2_triggers_total": len(bin_trig_ms),
        "okx_exact_bar_match_n": exact_match,
        "okx_within_4h_match_n": near_4h_match,
        "okx_within_4h_precision_pct": round(near_4h_match / max(len(okx_trig_ms), 1) * 100.0, 1),
        "bin_within_4h_recall_pct": round(bin_covered_4h / max(len(bin_trig_ms), 1) * 100.0, 1),
        "okx_within_24h_match_n": near_24h_match,
    })
    print("\n=== OKX POOL PROJECTION META ===")
    print(json.dumps(okx_meta, indent=2, ensure_ascii=False))

    # Build OKX signal dataframe enriched with causal regime
    okx_ev = pd.DataFrame({"event_ms": okx_trig_ms})
    okx_ev["split"] = np.where(okx_ev["event_ms"] < OOS_START_MS, "IS", "OOS")
    okx_ev["kind"] = "signal"
    okx_ev = okx_ev.merge(reg_df, left_on="event_ms", right_on="confirmed_ms", how="left")

    # Collect unique (event_ms, hold_h, sl_pct) specs across Binance R2 + controls + OKX triggers
    hold_sl_pairs = sorted({(int(c["hold_h"]), float(c["sl_pct"])) for c in LOCKED["candidates"]})
    all_ts_needed = sorted(set(ev_r2["event_ms"].to_numpy(np.int64).tolist()) | set(okx_trig_ms.tolist()))
    unique_specs = [(int(t), hh, sl) for t in all_ts_needed for (hh, sl) in hold_sl_pairs]

    # Single-shot NautilusTrader 1.231.0 5m execution on ETHUSDT, BTCUSDT, SOLUSDT (no resting TP -> zero OHLC/OLHC ambiguity)
    fills_by_sym: dict[str, pd.DataFrame] = {}
    bars_by_sym: dict[str, dict[str, np.ndarray]] = {}
    olhc_max_diff_pct = 0.0

    for sym in MAJORS:
        tick = float(man.loc[sym, "tick"])
        dec = int(man.loc[sym, "dec"])
        f_ohlc, bars = run_nautilus_5m_shorts(sym, tick, dec, unique_specs, intrabar_path="NA_NO_TP")
        fills_by_sym[sym] = f_ohlc
        bars_by_sym[sym] = bars

    # Save raw 5m Nautilus fills
    pd.concat(fills_by_sym.values(), ignore_index=True).to_parquet(HERE / "nautilus_5m_fills_majors.parquet", index=False)

    # Evaluate all 4 locked Binance candidates + 2 OKX pool mirrors (V0_okx & V3_okx)
    eval_specs: list[tuple[str, str, str, int, float, str]] = [
        (c["arm_id"], "BINANCE_632", c["label_zh"], int(c["hold_h"]), float(c["sl_pct"]), str(c["gate"]))
        for c in LOCKED["candidates"]
    ] + [
        ("V0_okx_mirror_144h", "OKX_CRYPTO_260", "OKX币池原生触发：原版基线（拿6天，20%止损）", 144, 0.20, "G0_none"),
        ("V3_okx_mirror_eth_weak", "OKX_CRYPTO_260", "OKX币池原生触发：仅ETH跑输BTC时空（拿6天，20%止损）", 144, 0.20, "G4_eth_weak_vs_btc"),
    ]

    summary_rows: list[dict[str, Any]] = []
    yearly_rows: list[dict[str, Any]] = []
    curves_dump: dict[str, Any] = {}

    for arm_id, pool_src, label_zh, hold_h, sl_pct, gate_id in eval_specs:
        src_sig_df = ev_r2[ev_r2["kind"] == "signal"].copy() if pool_src == "BINANCE_632" else okx_ev.copy()
        sig_mask = eval_gate_mask(src_sig_df, gate_id)
        sig_kept = src_sig_df[sig_mask].copy()

        # Controls (always from Binance R2 matched pool, both unconditional and gate-conditioned)
        rand_all = ev_r2[ev_r2["kind"] == "random_control"].copy()
        surge_all = ev_r2[ev_r2["kind"] == "surge_control"].copy()
        rand_cond = rand_all[eval_gate_mask(rand_all, gate_id)].copy()
        surge_cond = surge_all[eval_gate_mask(surge_all, gate_id)].copy()

        for sym in MAJORS:
            f_sym = fills_by_sym[sym]
            f_sub = f_sym[(f_sym["hold_h_cfg"] == hold_h) & (np.isclose(f_sym["sl_pct_cfg"], sl_pct))]

            sig_t = sig_kept[["event_ms", "split"]].merge(f_sub, on="event_ms", how="inner").sort_values("entry_ms")
            rand_u_t = rand_all[["event_ms", "split"]].merge(f_sub, on="event_ms", how="inner")
            surge_u_t = surge_all[["event_ms", "split"]].merge(f_sub, on="event_ms", how="inner")
            rand_c_t = rand_cond[["event_ms", "split"]].merge(f_sub, on="event_ms", how="inner")
            surge_c_t = surge_cond[["event_ms", "split"]].merge(f_sub, on="event_ms", how="inner")

            for sp in ("IS", "OOS", "FULL"):
                st = sig_t if sp == "FULL" else sig_t[sig_t["split"] == sp]
                ru = rand_u_t if sp == "FULL" else rand_u_t[rand_u_t["split"] == sp]
                su = surge_u_t if sp == "FULL" else surge_u_t[surge_u_t["split"] == sp]
                rc = rand_c_t if sp == "FULL" else rand_c_t[rand_c_t["split"] == sp]
                sc = surge_c_t if sp == "FULL" else surge_c_t[surge_c_t["split"] == sp]

                r0 = st["ret_pct_0slip"].to_numpy(float)
                r10 = st["ret_pct_10slip"].to_numpy(float)
                r15 = st["ret_pct_15slip"].to_numpy(float)
                wins = r0[r0 > 0]
                losses = -r0[r0 < 0]
                pf_val = float(wins.sum() / losses.sum()) if len(losses) and losses.sum() > 0 else (99.0 if len(wins) else 0.0)

                mtm0 = compute_exact_5m_mtm(st, bars_by_sym[sym], slip_bp=0.0)
                mtm10 = compute_exact_5m_mtm(st, bars_by_sym[sym], slip_bp=10.0)
                mtm15 = compute_exact_5m_mtm(st, bars_by_sym[sym], slip_bp=15.0)

                ex_ru, _lo_ru, _hi_ru, p_ru = boot_excess(r0, ru["ret_pct_0slip"].to_numpy(float), seed=101)
                ex_su, _lo_su, _hi_su, p_su = boot_excess(r0, su["ret_pct_0slip"].to_numpy(float), seed=202)
                ex_rc, lo_rc, hi_rc, p_rc = boot_excess(r0, rc["ret_pct_0slip"].to_numpy(float), seed=303)
                ex_sc, lo_sc, hi_sc, p_sc = boot_excess(r0, sc["ret_pct_0slip"].to_numpy(float), seed=404)

                summary_rows.append({
                    "arm_id": arm_id,
                    "pool_src": pool_src,
                    "symbol": sym,
                    "split": sp,
                    "hold_h": hold_h,
                    "sl_pct": sl_pct,
                    "gate": gate_id,
                    "n_trades": len(st),
                    "win_pct": round(float((r0 > 0).mean() * 100.0), 1) if len(r0) else 0.0,
                    "pf_0slip": round(pf_val, 3),
                    "mean_0slip_pct": round(float(r0.mean()), 3) if len(r0) else 0.0,
                    "median_0slip_pct": round(float(np.median(r0)), 3) if len(r0) else 0.0,
                    "mean_10slip_pct": round(float(r10.mean()), 3) if len(r10) else 0.0,
                    "mean_15slip_pct": round(float(r15.mean()), 3) if len(r15) else 0.0,
                    "stop_hit_pct": round(float(st["stop_hit"].mean() * 100.0), 1) if len(st) else 0.0,
                    "final_u_0slip": mtm0["final_u"],
                    "mtm5m_dd_0slip_pct": mtm0["mtm_5m_worst_dd_pct"],
                    "final_u_10slip": mtm10["final_u"],
                    "mtm5m_dd_10slip_pct": mtm10["mtm_5m_worst_dd_pct"],
                    "final_u_15slip": mtm15["final_u"],
                    "mtm5m_dd_15slip_pct": mtm15["mtm_5m_worst_dd_pct"],
                    "pass_dd_35_0slip": bool(mtm0["mtm_5m_worst_dd_pct"] <= 35.0),
                    "pass_dd_35_10slip": bool(mtm10["mtm_5m_worst_dd_pct"] <= 35.0),
                    "worst_dd_utc_0slip": mtm0["worst_dd_utc"],
                    "excess_vs_rand_uncond_pct": ex_ru,
                    "p_vs_rand_uncond": p_ru,
                    "excess_vs_surge_uncond_pct": ex_su,
                    "p_vs_surge_uncond": p_su,
                    "excess_vs_rand_cond_pct": ex_rc,
                    "ci_rand_cond": f"[{lo_rc:+.2f}, {hi_rc:+.2f}]" if np.isfinite(lo_rc) else "",
                    "p_vs_rand_cond": p_rc,
                    "excess_vs_surge_cond_pct": ex_sc,
                    "ci_surge_cond": f"[{lo_sc:+.2f}, {hi_sc:+.2f}]" if np.isfinite(lo_sc) else "",
                    "p_vs_surge_cond": p_sc,
                    "n_rand_cond": len(rc),
                    "n_surge_cond": len(sc),
                })

                if sym == "ETHUSDT" and sp == "FULL":
                    curves_dump[arm_id] = {
                        "label_zh": label_zh,
                        "curve_0slip": mtm0["curve"],
                        "curve_10slip": mtm10["curve"],
                        "mtm5m_dd_0slip_pct": mtm0["mtm_5m_worst_dd_pct"],
                        "mtm5m_dd_10slip_pct": mtm10["mtm_5m_worst_dd_pct"],
                    }

            # Yearly breakdown on ETHUSDT
            if sym == "ETHUSDT" and not sig_t.empty:
                st_yr = sig_t.copy()
                st_yr["year"] = pd.to_datetime(st_yr["entry_ms"], unit="ms", utc=True).dt.year
                for yr, grp in st_yr.groupby("year"):
                    r0 = grp["ret_pct_0slip"].to_numpy(float)
                    r10 = grp["ret_pct_10slip"].to_numpy(float)
                    yearly_rows.append({
                        "arm_id": arm_id,
                        "year": int(yr),
                        "n_trades": len(grp),
                        "win_pct": round(float((r0 > 0).mean() * 100.0), 1),
                        "mean_0slip_pct": round(float(r0.mean()), 2),
                        "worst_pct": round(float(r0.min()), 2),
                        "best_pct": round(float(r0.max()), 2),
                        "yr_ret_0slip_pct": round(float((np.prod(1.0 + r0 / 100.0) - 1.0) * 100.0), 1),
                        "yr_ret_10slip_pct": round(float((np.prod(1.0 + r10 / 100.0) - 1.0) * 100.0), 1),
                        "stop_hits": int(grp["stop_hit"].sum()),
                    })

    sum_df = pd.DataFrame(summary_rows)
    yr_df = pd.DataFrame(yearly_rows)
    sum_df.to_csv(HERE / "nautilus_checkup_summary.csv", index=False)
    yr_df.to_csv(HERE / "nautilus_eth_yearly_ledger.csv", index=False)
    (HERE / "eth_equity_curves.json").write_text(json.dumps(curves_dump, indent=2, ensure_ascii=False))

    out_summary = {
        "experiment_id": CFG["experiment_id"],
        "post_hoc_refinement": True,
        "elapsed_sec": round(time.time() - t0, 2),
        "ohlc_vs_olhc_max_diff_pct": olhc_max_diff_pct,
        "okx_projection": okx_meta,
        "eth_summary": sum_df[sum_df["symbol"] == "ETHUSDT"].to_dict(orient="records"),
    }
    (HERE / "summary.json").write_text(json.dumps(out_summary, indent=2, ensure_ascii=False))

    print("\n=== ETHUSDT NAUTILUS 5m CHECKUP SUMMARY ===")
    eth_view = sum_df[sum_df["symbol"] == "ETHUSDT"][[
        "arm_id", "split", "n_trades", "win_pct", "pf_0slip", "mean_0slip_pct", "mean_10slip_pct",
        "final_u_0slip", "mtm5m_dd_0slip_pct", "final_u_10slip", "mtm5m_dd_10slip_pct",
        "excess_vs_rand_cond_pct", "p_vs_rand_cond", "excess_vs_surge_cond_pct", "p_vs_surge_cond",
    ]]
    print(eth_view.to_string(index=False))

    print("\n=== ETHUSDT YEARLY LEDGER (V0 vs V2 vs V3 vs V3_okx) ===")
    yr_v = yr_df[yr_df["arm_id"].isin(["V0_base_144h_sl20", "V2_gate_btc30d_le15", "V3_gate_eth_weak_vs_btc", "V3_okx_mirror_eth_weak"])]
    print(yr_v.to_string(index=False))

    print("\n=== CROSS-COIN SANITY CHECK (FULL, 0slip) ===")
    cc = sum_df[(sum_df["split"] == "FULL") & (sum_df["pool_src"] == "BINANCE_632")][[
        "arm_id", "symbol", "n_trades", "win_pct", "mean_0slip_pct", "final_u_0slip", "mtm5m_dd_0slip_pct", "excess_vs_rand_cond_pct", "p_vs_rand_cond",
    ]]
    print(cc.to_string(index=False))
    print(f"\nCompleted single-shot NautilusTrader 5m audit in {out_summary['elapsed_sec']}s.")


if __name__ == "__main__":
    main()

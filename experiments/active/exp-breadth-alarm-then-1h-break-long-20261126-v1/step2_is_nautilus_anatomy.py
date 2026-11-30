"""Step 2 (STRICTLY IS-ONLY): NautilusTrader 1.231.0 anatomy of post-crash-alarm 1H breakouts (Long).

STRICT ANTI-LEAKAGE GUARANTEE:
  Loads ONLY IS entries (entry_ms < OOS_START_MS) and truncates bars strictly at OOS_START_MS.
  Runs NautilusTrader 1.231.0 native 1H hourly_close_mode across ALL 5,548 IS 1H breakouts +
  5,734 alarm_nonbreak_ctrl + 5,734 same_coin_rand_ctrl = 17,016 trades in one shot,
  then compares:
    - Post-alarm 1H breakouts (across 6 alarm tiers x 4 windows: 24h / 48h / 72h / 144h)
    - vs Ordinary 1H breakouts with NO prior alarm (plain_no_alarm_break)
    - vs Non-breakout coins bought randomly at the EXACT SAME post-alarm hour (alarm_nonbreak_ctrl -> Beta control)
    - vs Same-coin random longs (same_coin_rand_ctrl)
    - Plus univariate sub-filters (BTC 4H bear vs bull, early leader wave, turnover >= $30M/$50M, break cohort).

Run with:
  /Users/zhangzc/.local/bin/nautilus-python \
    experiments/active/exp-breadth-alarm-then-1h-break-long-20261126-v1/step2_is_nautilus_anatomy.py
"""
from __future__ import annotations

import json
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
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
MAKER_FEE = float(CFG["costs"]["maker_fee"])
TAKER_FEE = float(CFG["costs"]["taker_fee"])
H1_MS = 3_600_000
MAX_HOLD_H = 240

POLICY_H1_CLOUD = ExitPolicy(
    trail_arm_r=1e6,
    trail_atr_multiple=4.0,
    opposite_hour_exit=True,
    hour_exit_from_entry=True,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)


def compute_segmented_ema20_50(ts: np.ndarray, close: np.ndarray, step_ms: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    n = len(ts)
    ema20 = np.full(n, np.nan, dtype=np.float64)
    ema50 = np.full(n, np.nan, dtype=np.float64)
    blk = np.zeros(n, dtype=np.int64)
    if n == 0:
        return ema20, ema50, blk
    breaks = np.flatnonzero(np.diff(ts) != step_ms) + 1
    blk[breaks] = 1
    blk = np.cumsum(blk)
    a20, a50 = 2.0 / 21.0, 2.0 / 51.0
    for s, e in zip(np.concatenate(([0], breaks)), np.concatenate((breaks, [n]))):
        if e - s < 50:
            continue
        e20 = float(close[s])
        e50 = float(close[s])
        for i in range(s, e):
            px = float(close[i])
            if i > s:
                e20 = a20 * px + (1.0 - a20) * e20
                e50 = a50 * px + (1.0 - a50) * e50
            if i - s >= 50:
                ema20[i] = e20
                ema50[i] = e50
    return ema20, ema50, blk


def _worker_symbol_1h(
    task: tuple[str, float, int, pd.DataFrame, int],
) -> list[pd.DataFrame]:
    sym, tick, dec, entries_sym, hard_end_ms = task
    if entries_sym.empty:
        return []
    z1 = np.load(SHARED / "data_1h" / f"{sym}.npz")
    keep = (z1["ts"] + H1_MS) <= hard_end_ms
    ts1 = z1["ts"][keep].astype(np.int64)
    if len(ts1) < 60:
        return []
    o1, h1, l1, c1 = lt.snap_ohlc_to_tick(
        z1["open"][keep], z1["high"][keep], z1["low"][keep], z1["close"][keep], tick, dec,
    )
    v1 = z1["volume"][keep].astype(np.float64)
    cm1 = ts1 + H1_MS
    e20, e50, blk = compute_segmented_ema20_50(ts1, c1, H1_MS)
    cloud_dir = np.where(np.isfinite(e20) & np.isfinite(e50), np.where(e20 > e50, 1.0, -1.0), 0.0)
    idx_by_cm = {int(t): i for i, t in enumerate(cm1)}

    # Trailing 30d daily USD turnover on 1H
    usd_cs = np.concatenate(([0.0], np.cumsum(np.nan_to_num(c1 * v1, nan=0.0))))

    prep: list[dict[str, Any]] = []
    for r in entries_sym.itertuples(index=False):
        ei = idx_by_cm.get(int(r.entry_ms))
        if ei is None or ei + 1 >= len(ts1) or blk[ei + 1] != blk[ei]:
            continue
        ep = float(c1[ei])
        sp = float(r.stop_px)
        rk = ep - sp
        if ep <= 2.0 * tick or sp <= tick or rk < tick * (1.0 - 1e-7):
            continue
        lo_t = max(0, ei - 720)
        n_b = ei - lo_t
        turn30 = float((usd_cs[ei + 1] - usd_cs[lo_t]) / (n_b / 24.0)) if n_b >= 72 else float("nan")
        h1_bull_now = int(cloud_dir[ei] > 0)
        prep.append({
            "trade_id": str(r.trade_id),
            "matched_break_id": str(r.matched_break_id),
            "kind": str(r.kind),
            "split": str(r.split),
            "entry_ms": int(r.entry_ms),
            "entry_i": int(ei),
            "block": int(blk[ei]),
            "side": 1,
            "entry": ep,
            "stop": sp,
            "risk": rk,
            "end_i_req": int(ei) + MAX_HOLD_H,
            "turnover_30d_usd": turn30,
            "h1_cloud_green_at_entry": h1_bull_now,
        })
    if not prep:
        return []
    edf = pd.DataFrame(prep)
    parts: list[pd.DataFrame] = []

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
        for w_lo, w_hi, w_df in lt.merge_trade_windows(bg):
            w_lo, w_hi = max(blk_lo, int(w_lo)), min(blk_hi, int(w_hi))
            if w_hi <= w_lo:
                continue
            sub_cm = cm1[w_lo: w_hi + 1]
            frame = pd.DataFrame(
                {"open": o1[w_lo: w_hi + 1], "high": h1[w_lo: w_hi + 1], "low": l1[w_lo: w_hi + 1], "close": c1[w_lo: w_hi + 1]},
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
            res, _, _ = run_native(
                frame,
                np.full(len(frame), np.nan, dtype=np.float64),
                cloud_dir[w_lo: w_hi + 1],
                e_frame,
                POLICY_H1_CLOUD,
                tick=tick,
                symbol="TKN",
                execution_minutes=60,
                entry_order_mode="market",
            )
            res["entry_ms"] = sub_cm[res["entry_i"].to_numpy(np.int64)].astype(np.int64)
            res["exit_ms"] = sub_cm[res["exit_i"].to_numpy(np.int64)].astype(np.int64)
            res["hold_h"] = (res["exit_ms"] - res["entry_ms"]) / float(H1_MS)
            res["symbol"] = sym
            res = res.merge(
                w_df[["trade_id", "matched_break_id", "kind", "split", "turnover_30d_usd", "h1_cloud_green_at_entry"]],
                on="trade_id", how="left",
            )
            ep_a = res["entry"].to_numpy(float)
            xp_a = res["exit_price"].to_numpy(float)
            rk_a = res["risk"].to_numpy(float)
            gross_r = (xp_a - ep_a) / rk_a
            fee_r = (TAKER_FEE * ep_a + TAKER_FEE * xp_a) / rk_a
            slip10_r = (0.0010 * ep_a + 0.0010 * xp_a) / rk_a
            res["net_r_0slip"] = gross_r - fee_r
            res["net_r_10slip"] = res["net_r_0slip"] - slip10_r
            res["net_r_15slip"] = res["net_r_0slip"] - 1.5 * slip10_r
            res["net_pct_0slip"] = ((xp_a - ep_a) / ep_a - TAKER_FEE - TAKER_FEE * (xp_a / ep_a)) * 100.0
            parts.append(res)
    return parts


def paired_week_stats(sig_df: pd.DataFrame, ctrl_df: pd.DataFrame, r_col: str = "net_r_0slip", seed: int = 101) -> dict[str, Any]:
    if sig_df.empty:
        return {"n": 0}
    r = sig_df[r_col].to_numpy(float)
    wins = r[r > 0]
    losses = -r[r < 0]
    win_pct = float((r > 0).mean() * 100.0)
    payoff = float(wins.mean() / losses.mean()) if len(wins) and len(losses) else 0.0
    pf = float(wins.sum() / losses.sum()) if losses.sum() > 0 else (99.0 if wins.sum() > 0 else 0.0)

    ex_r = wk_p = day_eq = float("nan")
    if not ctrl_df.empty:
        cmap = ctrl_df.groupby("matched_break_id")[r_col].mean()
        p = sig_df[["matched_break_id", "entry_ms", r_col]].copy()
        p["c_r"] = p["matched_break_id"].map(cmap)
        p = p.dropna(subset=["c_r"])
        if len(p) >= 10:
            p["diff"] = p[r_col] - p["c_r"]
            dt = pd.to_datetime(p["entry_ms"], unit="ms", utc=True)
            p["wk"] = dt.dt.strftime("%G-W%V")
            p["day"] = dt.dt.strftime("%Y-%m-%d")
            g = p.groupby("wk")["diff"].agg(["sum", "count"])
            sums, cnts = g["sum"].to_numpy(float), g["count"].to_numpy(float)
            rng = np.random.default_rng(seed)
            idx = rng.integers(0, len(sums), size=(2000, len(sums)))
            boots = sums[idx].sum(axis=1) / cnts[idx].sum(axis=1)
            wk_p = round(float(np.mean(boots <= 0.0)), 4)
            ex_r = round(float(p["diff"].mean()), 4)
            day_eq = round(float(p.groupby("day")["diff"].mean().mean()), 4)

    return {
        "n": len(sig_df),
        "win_pct": round(win_pct, 1),
        "payoff_r": round(payoff, 2),
        "pf": round(pf, 3),
        "mean_r": round(float(r.mean()), 4),
        "sum_r": round(float(r.sum()), 1),
        "mean_pct": round(float(sig_df["net_pct_0slip"].mean()), 2),
        "ex_r": ex_r,
        "day_eq_ex": day_eq,
        "wk_p": wk_p,
    }


def main() -> None:
    t0 = time.time()
    man = pd.read_csv(SHARED / "universe_manifest.csv").set_index("symbol")
    bdf = pd.read_parquet(HERE / "all_1h_breaks_aligned.parquet")
    cdf = pd.read_parquet(HERE / "post_alarm_controls.parquet")

    # HARD IS-ONLY FILTER
    b_is = bdf[bdf["split"] == "IS"].copy()
    c_is = cdf[cdf["split"] == "IS"].copy()
    assert int(b_is["entry_ms"].max()) < OOS_START_MS
    assert int(c_is["entry_ms"].max()) < OOS_START_MS

    e_sig = b_is[["break_id", "symbol", "split", "entry_ms", "stop_px"]].copy()
    e_sig["trade_id"] = e_sig["break_id"]
    e_sig["matched_break_id"] = e_sig["break_id"]
    e_sig["kind"] = "signal"
    e_ctrl = c_is[["ctrl_id", "matched_break_id", "kind", "symbol", "split", "entry_ms", "stop_px"]].rename(
        columns={"ctrl_id": "trade_id"},
    )
    entries = pd.concat([
        e_sig[["trade_id", "matched_break_id", "kind", "symbol", "split", "entry_ms", "stop_px"]],
        e_ctrl[["trade_id", "matched_break_id", "kind", "symbol", "split", "entry_ms", "stop_px"]],
    ], ignore_index=True)

    tasks = []
    for sym, grp in entries.groupby("symbol"):
        if sym in man.index:
            tasks.append((str(sym), float(man.loc[sym, "tick"]), int(man.loc[sym, "dec"]), grp.copy(), OOS_START_MS))

    print(f"Running NautilusTrader 1.231.0 1H hourly_close_mode on IS-ONLY ({len(entries)} trades across {len(tasks)} symbols)...")
    parts: list[pd.DataFrame] = []
    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex:
        for fut in as_completed([ex.submit(_worker_symbol_1h, t) for t in tasks]):
            parts.extend(fut.result())

    res_is = pd.concat(parts, ignore_index=True)
    assert int(res_is["exit_ms"].max()) <= OOS_START_MS
    res_is.to_parquet(HERE / "is_nautilus_1h_results.parquet", index=False)

    # Merge alignment features onto signal results
    drop_dup = [c for c in ["symbol", "split", "entry_ms", "stop_px", "risk", "entry_px"] if c in b_is.columns]
    s_is = res_is[res_is["kind"] == "signal"].merge(
        b_is.drop(columns=drop_dup), left_on="trade_id", right_on="break_id", how="left",
    )
    anb_is = res_is[res_is["kind"] == "alarm_nonbreak_ctrl"]
    scr_is = res_is[res_is["kind"] == "same_coin_rand_ctrl"]

    # 1. Benchmark: Ordinary 1H breakouts with NO prior alarm (in_any_alarm_144h == 0) vs ALL IS breakouts
    no_al = s_is[s_is["in_any_alarm_144h"] == 0]
    st_no_al = paired_week_stats(no_al, pd.DataFrame(), "net_r_0slip")
    st_no_al10 = paired_week_stats(no_al, pd.DataFrame(), "net_r_10slip")
    st_all = paired_week_stats(s_is, pd.DataFrame(), "net_r_0slip")
    st_all10 = paired_week_stats(s_is, pd.DataFrame(), "net_r_10slip")
    print("\n=== [IS-ONLY] BASELINES (1H Break -> 1H Cloud Exit, 240h cap) ===")
    print(f"  ALL 1H Breaks (no filter):   n={st_all['n']:4d} | win={st_all['win_pct']:4.1f}% | payoff={st_all['payoff_r']:.2f} | PF={st_all['pf']:.3f} | r0={st_all['mean_r']:+.4f} | r10={st_all10['mean_r']:+.4f} | sumR={st_all['sum_r']:+.1f}")
    print(f"  NO-ALARM 1H Breaks (基线对照): n={st_no_al['n']:4d} | win={st_no_al['win_pct']:4.1f}% | payoff={st_no_al['payoff_r']:.2f} | PF={st_no_al['pf']:.3f} | r0={st_no_al['mean_r']:+.4f} | r10={st_no_al10['mean_r']:+.4f} | sumR={st_no_al['sum_r']:+.1f}")

    # 2. Grid: 6 alarm tiers x 4 post-alarm windows
    grid_rows: list[dict[str, Any]] = []
    for tname in ("abs25", "abs40", "abs50q", "pct10", "pct15", "pct12q"):
        col = f"hrs_since_{tname}"
        for wh in (24, 48, 72, 144):
            sub = s_is[s_is[col] <= wh]
            ids = set(sub["trade_id"])
            st0 = paired_week_stats(sub, scr_is[scr_is["matched_break_id"].isin(ids)], "net_r_0slip", seed=101)
            st10 = paired_week_stats(sub, scr_is[scr_is["matched_break_id"].isin(ids)], "net_r_10slip", seed=102)
            st_nb = paired_week_stats(sub, anb_is[anb_is["matched_break_id"].isin(ids)], "net_r_0slip", seed=103)
            grid_rows.append({
                "tier": tname,
                "win_h": wh,
                "n": st0["n"],
                "win_pct": st0["win_pct"],
                "payoff_r": st0["payoff_r"],
                "pf": st0["pf"],
                "mean_r0": st0["mean_r"],
                "mean_r10": st10["mean_r"],
                "vs_no_alarm_r0": round(st0["mean_r"] - st_no_al["mean_r"], 4),
                "vs_nonbrk_beta_ex": st_nb["ex_r"],
                "vs_nonbrk_wk_p": st_nb["wk_p"],
                "vs_rand_ex": st0["ex_r"],
                "vs_rand_wk_p": st0["wk_p"],
                "day_eq_vs_rand": st0["day_eq_ex"],
            })
    gdf = pd.DataFrame(grid_rows)
    gdf.to_csv(HERE / "is_alarm_tier_window_grid.csv", index=False)
    print("\n=== [IS-ONLY] POST-ALARM 1H BREAKOUTS: 6 TIERS x 4 WINDOWS ===")
    print(gdf.to_string(index=False))

    # 3. Univariate sub-anatomy on core post-alarm buckets (abs40 <=72h, pct15 <=72h, pct12q <=72h, pct10 <=48h)
    sub_rows: list[dict[str, Any]] = []
    for base_lbl, base_mask in [
        ("abs40_48h", s_is["hrs_since_abs40"] <= 48),
        ("abs40_72h", s_is["hrs_since_abs40"] <= 72),
        ("pct15_48h", s_is["hrs_since_pct15"] <= 48),
        ("pct15_72h", s_is["hrs_since_pct15"] <= 72),
        ("pct12q_72h", s_is["hrs_since_pct12q"] <= 72),
        ("pct10_144h", s_is["hrs_since_pct10"] <= 144),
    ]:
        sb = s_is[base_mask.fillna(False)]
        for fn, fm in [
            ("F0_all", pd.Series(True, index=sb.index)),
            ("F1_btc4h_bull", sb["btc_4h_bull"] == 1),
            ("F2_btc4h_bear", sb["btc_4h_bull"] == 0),
            ("F3_btc1h_bull", sb["btc_1h_bull"] == 1),
            ("F4_h1_cloud_green", sb["h1_cloud_green_at_entry"] == 1),
            ("F5_turn_ge30m", sb["turnover_30d_usd"] >= 3e7),
            ("F6_turn_ge50m", sb["turnover_30d_usd"] >= 5e7),
            ("F7_cohort_brk_ge3", sb["break_cohort_4h_n"] >= 3),
            ("F8_risk_le6pct", sb["risk_pct"] <= 6.0),
        ]:
            sm = sb[fm.fillna(False)]
            if len(sm) < 25:
                continue
            ids = set(sm["trade_id"])
            st0 = paired_week_stats(sm, scr_is[scr_is["matched_break_id"].isin(ids)], "net_r_0slip", seed=201)
            st10 = paired_week_stats(sm, scr_is[scr_is["matched_break_id"].isin(ids)], "net_r_10slip", seed=202)
            st_nb = paired_week_stats(sm, anb_is[anb_is["matched_break_id"].isin(ids)], "net_r_0slip", seed=203)
            sub_rows.append({
                "base": base_lbl,
                "filter": fn,
                "n": st0["n"],
                "win_pct": st0["win_pct"],
                "payoff_r": st0["payoff_r"],
                "pf": st0["pf"],
                "mean_r0": st0["mean_r"],
                "mean_r10": st10["mean_r"],
                "sum_r0": st0["sum_r"],
                "vs_nonbrk_ex": st_nb["ex_r"],
                "vs_nonbrk_wk_p": st_nb["wk_p"],
                "vs_rand_ex": st0["ex_r"],
                "vs_rand_wk_p": st0["wk_p"],
            })
    sdf = pd.DataFrame(sub_rows)
    sdf.to_csv(HERE / "is_subfilter_anatomy.csv", index=False)
    print("\n=== [IS-ONLY] TOP SUB-FILTERS (sorted by mean_r10, n >= 40) ===")
    print(sdf[sdf["n"] >= 40].sort_values("mean_r10", ascending=False).head(20).to_string(index=False))
    print(f"\nCompleted Step 2 IS-ONLY Nautilus 1H anatomy in {time.time() - t0:.2f}s.")


if __name__ == "__main__":
    main()

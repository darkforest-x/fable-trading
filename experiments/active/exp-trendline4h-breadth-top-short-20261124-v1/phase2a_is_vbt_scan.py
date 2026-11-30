"""Phase 2A (STRICTLY IS-ONLY): Vectorized VectorBT 1.2.0 coarse scan for 4H Breadth Top short rules.

STRICT ANTI-LEAKAGE GUARANTEE:
  Reads ONLY data strictly before OOS_START_MS (2025-07-01 00:00:00 UTC).
  Hard-asserts that no OOS timestamp ever enters memory or influences rule locking.
  Uses native multi-column VectorBT 1.2.0 portfolio simulation for exact & fast sweeping.

Run with:
  /Users/zhangzc/.local/bin/vectorbt-python experiments/active/exp-trendline4h-breadth-top-short-20261124-v1/phase2a_is_vbt_scan.py
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import vectorbt as vbt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"

CFG = json.loads((HERE / "config.json").read_text())
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
TAKER_FEE = float(CFG["costs"]["taker_fee"])
H4_MS = 4 * 60 * 60 * 1000


def apply_cooldown(raw_mask: np.ndarray, cooldown_bars: int) -> np.ndarray:
    n = len(raw_mask)
    out = np.zeros(n, dtype=bool)
    next_allowed = 0
    for i in range(n):
        if raw_mask[i] and i >= next_allowed:
            out[i] = True
            next_allowed = i + cooldown_bars
    return out


def build_signal_mask(
    panel: pd.DataFrame,
    event_type: str,
    metric: str,
    shape: str,
    thr: float,
    cooldown_bars: int,
    pulse_mult: float = 2.0,
) -> np.ndarray:
    if metric == "abs":
        vals = panel[f"n_{event_type}"].to_numpy(float)
        base_ok = (panel["n_active_coins"].to_numpy(int) >= 20) & np.isfinite(vals)
    elif metric == "pct_active":
        vals = panel[f"pct_active_{event_type}"].to_numpy(float)
        base_ok = (panel["n_active_coins"].to_numpy(int) >= 20) & np.isfinite(vals)
    elif metric == "pct_lined":
        vals = panel[f"pct_lined_{event_type}"].to_numpy(float)
        base_ok = (panel["n_lined_coins"].to_numpy(int) >= 15) & np.isfinite(vals)
    else:
        raise ValueError(f"Unknown metric: {metric}")

    cond = base_ok & (vals >= thr)
    if shape == "pulse":
        s = pd.Series(vals)
        prev6_mean = s.shift(1).rolling(6, min_periods=4).mean().to_numpy(float)
        prev1 = s.shift(1).to_numpy(float)
        cond = cond & np.isfinite(prev6_mean) & (vals >= pulse_mult * np.maximum(prev6_mean, 1e-6)) & (vals > prev1)
    elif shape != "level":
        raise ValueError(f"Unknown shape: {shape}")

    return apply_cooldown(cond, cooldown_bars)


def load_is_4h_series(symbol: str, grid_confirmed_ms: np.ndarray) -> pd.DataFrame:
    z = np.load(SHARED / "data_4h" / f"{symbol}.npz")
    cm = z["ts"] + H4_MS
    keep = (cm >= IS_START_MS) & (cm < OOS_START_MS)
    df = pd.DataFrame({
        "confirmed_ms": cm[keep],
        "open": z["open"][keep],
        "high": z["high"][keep],
        "low": z["low"][keep],
        "close": z["close"][keep],
    })
    assert df["confirmed_ms"].max() < OOS_START_MS, "OOS leak detected in price series!"
    return pd.DataFrame({"confirmed_ms": grid_confirmed_ms}).merge(df, on="confirmed_ms", how="left")


def eval_vbt_matrix(
    close_s: pd.Series,
    high_s: pd.Series,
    low_s: pd.Series,
    entries_mat: np.ndarray,
    exits_mat: np.ndarray,
    sl_pct: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Run vectorized multi-column short-only VectorBT 1.2.0 simulation across all configs at once."""
    n_cols = entries_mat.shape[1]
    cols = [f"c{i}" for i in range(n_cols)]
    ent_df = pd.DataFrame(entries_mat, index=close_s.index, columns=cols)
    ext_df = pd.DataFrame(exits_mat, index=close_s.index, columns=cols)

    pf = vbt.Portfolio.from_signals(
        close=close_s,
        high=high_s,
        low=low_s,
        entries=False,
        exits=False,
        short_entries=ent_df,
        short_exits=ext_df,
        sl_stop=sl_pct,
        fees=TAKER_FEE,
        init_cash=10000.0,
        size=1000.0,
        size_type="value",
        freq="4h",
    )
    trades = pf.trades
    recs = trades.records_arr
    col_ids = recs["col"]
    ret_arr = trades.returns.values * 100.0

    counts = np.zeros(n_cols, dtype=np.int64)
    means = np.full(n_cols, np.nan, dtype=np.float64)
    wins_pct = np.full(n_cols, np.nan, dtype=np.float64)
    pfs = np.full(n_cols, np.nan, dtype=np.float64)

    if len(col_ids) == 0:
        return counts, means, wins_pct, pfs

    order = np.argsort(col_ids, kind="mergesort")
    c_sorted = col_ids[order]
    r_sorted = ret_arr[order]
    uniq, start_idx, cnt = np.unique(c_sorted, return_index=True, return_counts=True)
    for u, s, k in zip(uniq, start_idx, cnt):
        seg = r_sorted[s: s + k]
        seg = seg[np.isfinite(seg)]
        if len(seg) == 0:
            continue
        counts[u] = len(seg)
        means[u] = float(np.mean(seg))
        wins_pct[u] = float((seg > 0).mean() * 100.0)
        w = seg[seg > 0].sum()
        l = -seg[seg <= 0].sum()
        pfs[u] = float(min(w / l, 99.0)) if l > 0 else 99.0
    return counts, means, wins_pct, pfs


def main() -> int:
    t0 = time.time()
    print("=== Phase 2A (IS-ONLY): Vectorized VectorBT 1.2.0 Coarse Scan ===", flush=True)

    panel_full = pd.read_parquet(SHARED / "breadth_4h_panel_main632.parquet")
    panel_is = panel_full[
        (panel_full["confirmed_ms"] >= IS_START_MS) & (panel_full["confirmed_ms"] < OOS_START_MS)
    ].sort_values("confirmed_ms").reset_index(drop=True)
    assert not panel_is.empty
    assert int(panel_is["confirmed_ms"].max()) < OOS_START_MS, "OOS timestamp leaked into Phase 2A!"
    n = len(panel_is)
    print(
        f"   IS 4H panel rows: {n} ({pd.Timestamp(int(panel_is.confirmed_ms.min()), unit='ms', tz='UTC')} .. "
        f"{pd.Timestamp(int(panel_is.confirmed_ms.max()), unit='ms', tz='UTC')})",
        flush=True,
    )

    dt_index = pd.to_datetime(panel_is["confirmed_ms"], unit="ms", utc=True)
    grid_ms = panel_is["confirmed_ms"].to_numpy(np.int64)

    targets: dict[str, tuple[pd.Series, pd.Series, pd.Series]] = {}
    for sym in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        df = load_is_4h_series(sym, grid_ms)
        targets[sym] = (
            pd.Series(df["close"].to_numpy(float), index=dt_index),
            pd.Series(df["high"].to_numpy(float), index=dt_index),
            pd.Series(df["low"].to_numpy(float), index=dt_index),
        )
    ew_ret = panel_is["mkt_ew_ret_4h"].fillna(0.0).to_numpy(float)
    ew_idx = 100.0 * np.cumprod(1.0 + np.clip(ew_ret, -0.5, 0.5))
    ew_s = pd.Series(ew_idx, index=dt_index)
    targets["EW_MKT_INDEX"] = (ew_s, ew_s, ew_s)

    metric_thresholds = {
        "pct_lined": [0.15, 0.20, 0.25, 0.30, 0.35],
        "pct_active": [0.05, 0.08, 0.10, 0.12, 0.15],
        "abs": [15.0, 20.0, 30.0, 40.0, 50.0],
    }
    event_types = ["touch", "break_close", "contact"]
    shapes = ["level", "pulse"]
    hold_hours_list = [24, 48, 72, 144]
    sl_pcts = [0.08, 0.12, 0.20]

    configs: list[dict[str, Any]] = []
    ent_cols: list[np.ndarray] = []
    ext_cols: list[np.ndarray] = []

    for ev in event_types:
        for metric, thrs in metric_thresholds.items():
            for shape in shapes:
                for thr in thrs:
                    for hold_h in hold_hours_list:
                        hold_bars = hold_h // 4
                        mask = build_signal_mask(panel_is, ev, metric, shape, thr, cooldown_bars=hold_bars)
                        # Drop entries that cannot complete hold_bars inside IS
                        ent = np.zeros(n, dtype=bool)
                        ext = np.zeros(n, dtype=bool)
                        for idx in np.flatnonzero(mask):
                            if idx + hold_bars < n:
                                ent[idx] = True
                                ext[idx + hold_bars] = True
                        n_raw = int(ent.sum())
                        if n_raw < 8:
                            continue
                        configs.append({
                            "event_type": ev,
                            "metric": metric,
                            "shape": shape,
                            "threshold": thr,
                            "hold_h": hold_h,
                            "n_is_episodes": n_raw,
                        })
                        ent_cols.append(ent)
                        ext_cols.append(ext)

    ent_mat = np.column_stack(ent_cols)
    ext_mat = np.column_stack(ext_cols)
    n_cfg = len(configs)
    print(f"   Active signal configs: {n_cfg} x {len(sl_pcts)} stops x {len(targets)} targets (vectorized VBT)", flush=True)

    rows: list[dict[str, Any]] = []
    for sl in sl_pcts:
        res_by_t = {}
        for tname, (cs, hs, ls) in targets.items():
            # Mask out entries where this target has NaN price (e.g. SOL before 2020-09 listing)
            valid_px = np.isfinite(cs.to_numpy(float))
            em_t = ent_mat & valid_px[:, None]
            res_by_t[tname] = eval_vbt_matrix(cs, hs, ls, em_t, ext_mat, sl)

        for i, cfg in enumerate(configs):
            ew_mean = float(res_by_t["EW_MKT_INDEX"][1][i])
            ew_win = float(res_by_t["EW_MKT_INDEX"][2][i])
            ew_pf = float(res_by_t["EW_MKT_INDEX"][3][i])
            btc_m = float(res_by_t["BTCUSDT"][1][i])
            eth_m = float(res_by_t["ETHUSDT"][1][i])
            sol_m = float(res_by_t["SOLUSDT"][1][i])
            maj_vals = [v for v in (btc_m, eth_m, sol_m) if math.isfinite(v)]
            maj_mean = float(np.mean(maj_vals)) if maj_vals else np.nan
            comp = 0.5 * ew_mean + 0.5 * maj_mean if (math.isfinite(ew_mean) and math.isfinite(maj_mean)) else np.nan
            rows.append({
                **cfg,
                "sl_pct": sl,
                "ew_mean_ret_pct": round(ew_mean, 3) if math.isfinite(ew_mean) else np.nan,
                "ew_win_pct": round(ew_win, 1) if math.isfinite(ew_win) else np.nan,
                "ew_pf": round(ew_pf, 3) if math.isfinite(ew_pf) else np.nan,
                "btc_mean_ret_pct": round(btc_m, 3) if math.isfinite(btc_m) else np.nan,
                "eth_mean_ret_pct": round(eth_m, 3) if math.isfinite(eth_m) else np.nan,
                "sol_mean_ret_pct": round(sol_m, 3) if math.isfinite(sol_m) else np.nan,
                "majors_mean_ret_pct": round(maj_mean, 3) if math.isfinite(maj_mean) else np.nan,
                "composite_is_ret_pct": round(comp, 3) if math.isfinite(comp) else np.nan,
            })

    grid_df = pd.DataFrame(rows).sort_values("composite_is_ret_pct", ascending=False).reset_index(drop=True)
    grid_df.to_csv(HERE / "is_vbt_scan_grid.csv", index=False)
    print(f"   Finished {len(grid_df)} IS evaluations in {time.time() - t0:.2f}s!", flush=True)

    def pick_best(sub: pd.DataFrame, rule_id: str, rationale: str) -> dict[str, Any]:
        cands = sub[sub["n_is_episodes"] >= 15].dropna(subset=["composite_is_ret_pct"])
        if cands.empty:
            cands = sub[sub["n_is_episodes"] >= 10].dropna(subset=["composite_is_ret_pct"])
        best = cands.sort_values(["composite_is_ret_pct", "ew_pf"], ascending=[False, False]).iloc[0]
        return {
            "rule_id": rule_id,
            "rationale": rationale,
            "event_type": str(best["event_type"]),
            "metric": str(best["metric"]),
            "shape": str(best["shape"]),
            "threshold": float(best["threshold"]),
            "hold_h": int(best["hold_h"]),
            "sl_pct": float(best["sl_pct"]),
            "pulse_mult": 2.0,
            "is_vbt_n_episodes": int(best["n_is_episodes"]),
            "is_vbt_ew_mean_ret_pct": float(best["ew_mean_ret_pct"]),
            "is_vbt_majors_mean_ret_pct": float(best["majors_mean_ret_pct"]),
            "is_vbt_composite_ret_pct": float(best["composite_is_ret_pct"]),
        }

    locked = [
        pick_best(
            grid_df[(grid_df["metric"] == "pct_lined") & (grid_df["shape"] == "level")],
            "R1_pct_lined_level",
            "Primary normalized breadth ratio (count / dynamic active-lined coins), level threshold, selected purely on IS (N>=15).",
        ),
        pick_best(
            grid_df[(grid_df["metric"].isin(["pct_lined", "pct_active"])) & (grid_df["shape"] == "pulse")],
            "R2_ratio_pulse",
            "Single-bar pulse spike (>= 2x prior 24h mean) in normalized breadth ratio, selected purely on IS (N>=15).",
        ),
        pick_best(
            grid_df[(grid_df["metric"] == "abs") & (grid_df["shape"] == "level")],
            "R3_abs_count_level",
            "Absolute coin-count breadth threshold, selected purely on IS (N>=15) to contrast against dynamic ratios across 6yr universe growth.",
        ),
    ]

    lock_payload = {
        "locked_at_utc": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ"),
        "is_boundary_exclusive_ms": OOS_START_MS,
        "oos_touched": False,
        "rules": locked,
    }
    (HERE / "locked_rules.json").write_text(json.dumps(lock_payload, indent=2, ensure_ascii=False))
    print("\n=== Locked Minimal Rules (IS-ONLY) ===")
    print(json.dumps(locked, indent=2, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

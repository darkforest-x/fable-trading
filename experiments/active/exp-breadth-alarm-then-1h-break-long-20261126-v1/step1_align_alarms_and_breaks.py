"""Step 1 (PURE CAUSAL EVENT ALIGNMENT — ZERO P&L COMPUTATION):
Aligns 6 years (2020-03-01 ~ 2026-10-27) of market-wide Monday-1.618 lower-band crash alarms
(events.csv.gz) with all 10,649 V1.9 1H-breakout-of-4H-trendline events across 632 crypto perpetuals.

Strictly causal guarantees:
  - Every alarm timestamp used is its EXACT confirmation timestamp:
      * immediate alarm tiers (abs25 / abs40 / pct10 / pct15): known_ms (5m bar close)
      * 30m-quiet alarm tiers (abs50_quiet / pct12_quiet): decision_ms (known_ms + 30m)
  - A breakout at break_confirm_ms only sees alarms with alarm_confirm_ms <= break_confirm_ms.
  - Builds 3 strict within-split benchmarks for post-alarm breakouts:
      1. plain_no_alarm_break: ordinary 1H breakouts with NO alarm (>=10% or >=25 coins) in prior 144h.
      2. alarm_nonbreak_ctrl:  1:2 random active coins at the EXACT SAME break_confirm_ms that did NOT
         break a 4H trendline within +-48h, with identical risk_pct stop (isolates breakout alpha from
         broad post-crash market rebound Beta!).
      3. same_coin_rand_ctrl:  1:2 same-coin, same-split, +-30d random longs (ex break +-48h) with
         identical risk_pct stop.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python \
    experiments/active/exp-breadth-alarm-then-1h-break-long-20261126-v1/step1_align_alarms_and_breaks.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
ALARM_SRC = ROOT / "experiments/active/exp-monday-breadth-six-day-excursions-20261108-v1/events.csv.gz"
sys.path.insert(0, str(SHARED))

import lib_trendline as lt

CFG = json.loads((HERE / "config.json").read_text())
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
OOS_END_MS = int(CFG["splits"]["oos_end_ms"])
MIN_RISK = float(CFG["risk_pct_bounds"][0])
MAX_RISK = float(CFG["risk_pct_bounds"][1])

H1_MS = 3_600_000
M5_MS = 300_000


def _to_ms(series: pd.Series) -> np.ndarray:
    return pd.to_datetime(series, utc=True).dt.as_unit("ms").astype("int64").to_numpy()


def main() -> None:
    t0 = time.time()

    # 1. Load clean active-coin counts from shared 4H breadth panel (for scale-invariant alarm %)
    bp4 = pd.read_parquet(SHARED / "breadth_4h_panel_main632.parquet").sort_values("confirmed_ms").reset_index(drop=True)
    btc1 = pd.read_parquet(SHARED / "btc_regime_1h.parquet").sort_values("confirmed_ms").reset_index(drop=True)
    man = pd.read_csv(SHARED / "universe_manifest.csv").set_index("symbol")

    # 2. Load 6-year Monday 1.618 lower-band breadth alarms (deduplicate to unique 5m bars via asset=='BTC')
    ev_raw = pd.read_csv(ALARM_SRC)
    al = ev_raw[ev_raw["asset"] == "BTC"].copy()
    al["known_ms"] = _to_ms(al["known"])
    al["decision_ms"] = _to_ms(al["decision"])
    al = al[(al["known_ms"] >= IS_START_MS - 14 * 86_400_000) & (al["known_ms"] < OOS_END_MS)].sort_values("known_ms").reset_index(drop=True)

    # Align strictly backward to active_coins count at alarm time
    al = pd.merge_asof(
        al,
        bp4[["confirmed_ms", "n_active_coins"]].rename(columns={"confirmed_ms": "bp4_ms"}),
        left_on="known_ms", right_on="bp4_ms", direction="backward",
    )
    al["n_active_coins"] = al["n_active_coins"].fillna(40).clip(lower=20)
    al["alarm_pct_active"] = al["initial"].to_numpy(float) / al["n_active_coins"].to_numpy(float)
    al["is_quiet_30m"] = (al["new_coins"].to_numpy(int) == 0)

    # Extract sorted confirmation timestamps for each of the 6 causal alarm tiers
    tier_ts: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    tier_defs = [
        ("abs25", al["initial"] >= 25, "known_ms"),
        ("abs40", al["initial"] >= 40, "known_ms"),
        ("abs50q", (al["initial"] >= 50) & al["is_quiet_30m"], "decision_ms"),
        ("pct10", al["alarm_pct_active"] >= 0.10, "known_ms"),
        ("pct15", al["alarm_pct_active"] >= 0.15, "known_ms"),
        ("pct12q", (al["alarm_pct_active"] >= 0.12) & al["is_quiet_30m"], "decision_ms"),
    ]
    print("=== ALARM TIER COUNTS (IS vs OOS, unique 5m trigger bars / 24h-clustered episodes) ===")
    alarm_summary: list[dict[str, Any]] = []
    for tname, mask, ts_col in tier_defs:
        sub = al[mask].sort_values(ts_col)
        tms = sub[ts_col].to_numpy(np.int64)
        inits = sub["initial"].to_numpy(int)
        pcts = sub["alarm_pct_active"].to_numpy(float)
        tier_ts[tname] = (tms, inits, pcts)

        # Count distinct episodes separated by >= 24h
        def _count_eps(arr: np.ndarray) -> int:
            if len(arr) == 0:
                return 0
            c = 1
            last = arr[0]
            for v in arr[1:]:
                if v - last >= 24 * H1_MS:
                    c += 1
                    last = v
            return c

        is_m = (tms >= IS_START_MS) & (tms < OOS_START_MS)
        oos_m = (tms >= OOS_START_MS) & (tms < OOS_END_MS)
        row_s = {
            "tier": tname,
            "is_bars": int(is_m.sum()),
            "is_episodes_24h": _count_eps(tms[is_m]),
            "oos_bars": int(oos_m.sum()),
            "oos_episodes_24h": _count_eps(tms[oos_m]),
        }
        alarm_summary.append(row_s)
        print(f"  {tname:8s}: IS {row_s['is_bars']:4d} bars ({row_s['is_episodes_24h']:3d} eps) | OOS {row_s['oos_bars']:4d} bars ({row_s['oos_episodes_24h']:3d} eps)")

    # 3. Load all 10,649 V1.9 1H breakouts on main632
    ev1 = pd.read_parquet(SHARED / "v19_events_1h_main632.parquet")
    brk = ev1[ev1["kind"] == "break"].copy()
    brk = brk[(brk["confirmed_ms"] >= IS_START_MS) & (brk["confirmed_ms"] < OOS_END_MS - 4 * H1_MS)].copy()
    brk = brk.sort_values(["confirmed_ms", "symbol"]).reset_index(drop=True)

    # Filter valid tick-aligned stop & risk bounds (exact Phase 1 L3 stop definition: prebreak_low)
    valid_rows: list[dict[str, Any]] = []
    for r in brk.itertuples(index=False):
        sym = str(r.symbol)
        if sym not in man.index:
            continue
        tick = float(man.loc[sym, "tick"])
        dec = int(man.loc[sym, "dec"])
        ep = lt.align_tick(float(r.close), tick, dec, "round")
        sp = lt.align_tick(float(r.prebreak_low), tick, dec, "floor")
        rk = ep - sp
        if ep <= 2.0 * tick or sp <= tick or rk < tick * (1.0 - 1e-7):
            continue
        rk_frac = rk / ep
        if rk_frac < MIN_RISK or rk_frac > MAX_RISK:
            continue
        ems = int(r.confirmed_ms)
        valid_rows.append({
            "break_id": f"brk_{sym}_{ems}",
            "symbol": sym,
            "split": "IS" if ems < OOS_START_MS else "OOS",
            "entry_ms": ems,
            "candle_ms": int(r.candle_ms),
            "entry_px": ep,
            "stop_px": sp,
            "risk": rk,
            "risk_pct": round(rk_frac * 100.0, 4),
            "line_level": float(r.level),
            "break_dist_pct": round((ep / max(float(r.level), 1e-9) - 1.0) * 100.0, 3),
        })

    bdf = pd.DataFrame(valid_rows).sort_values(["entry_ms", "symbol"]).reset_index(drop=True)

    # Deduplicate same symbol within 24h (keep first breakout)
    keep_dedup = np.ones(len(bdf), dtype=bool)
    last_by_sym: dict[str, int] = {}
    for i, r in enumerate(bdf[["symbol", "entry_ms"]].itertuples(index=False)):
        prev = last_by_sym.get(r.symbol, -1)
        if prev > 0 and r.entry_ms - prev < 24 * H1_MS:
            keep_dedup[i] = False
        else:
            last_by_sym[r.symbol] = r.entry_ms
    bdf = bdf[keep_dedup].reset_index(drop=True)

    # 4. Strictly causal backward alignment to each alarm tier
    ems_arr = bdf["entry_ms"].to_numpy(np.int64)
    for tname, (tms, inits, pcts) in tier_ts.items():
        if len(tms) == 0:
            bdf[f"hrs_since_{tname}"] = np.nan
            bdf[f"alarm_{tname}_init"] = 0
            bdf[f"alarm_{tname}_pct"] = 0.0
            continue
        idx = np.searchsorted(tms, ems_arr, side="right") - 1
        hrs = np.full(len(ems_arr), np.nan, dtype=float)
        a_init = np.zeros(len(ems_arr), dtype=int)
        a_pct = np.zeros(len(ems_arr), dtype=float)
        ok = idx >= 0
        hrs[ok] = (ems_arr[ok] - tms[idx[ok]]) / float(H1_MS)
        a_init[ok] = inits[idx[ok]]
        a_pct[ok] = pcts[idx[ok]] * 100.0
        bdf[f"hrs_since_{tname}"] = np.round(hrs, 2)
        bdf[f"alarm_{tname}_init"] = a_init
        bdf[f"alarm_{tname}_pct"] = np.round(a_pct, 2)

    # Attach strictly causal BTC 4H & 1H regime at entry_ms
    bdf = pd.merge_asof(
        bdf,
        bp4[["confirmed_ms", "btc_4h_bull", "btc_trend_30d", "btc_ret_24h", "n_active_coins"]].rename(
            columns={"confirmed_ms": "bp4_ms"},
        ),
        left_on="entry_ms", right_on="bp4_ms", direction="backward",
    )
    if "btc_1h_bull" not in btc1.columns and "btc_1h_ema20" in btc1.columns and "btc_1h_ema50" in btc1.columns:
        btc1["btc_1h_bull"] = (btc1["btc_1h_ema20"] > btc1["btc_1h_ema50"]).astype(int)
    if "btc_1h_bull" in btc1.columns:
        bdf = pd.merge_asof(
            bdf,
            btc1[["confirmed_ms", "btc_1h_bull"]].rename(columns={"confirmed_ms": "btc1_ms"}),
            left_on="entry_ms", right_on="btc1_ms", direction="backward",
        )
    else:
        bdf["btc_1h_bull"] = np.nan

    # Flag: how many coins broke 1H trendline in the same 4H burst window [entry_ms - 4h, entry_ms]
    hi_b = np.searchsorted(ems_arr, ems_arr, side="right")
    lo_b = np.searchsorted(ems_arr, ems_arr - 4 * H1_MS, side="left")
    bdf["break_cohort_4h_n"] = (hi_b - lo_b).astype(int)

    # Flag: was this coin one of the EARLY leaders after pct10/abs40 alarm? (first 24h vs 24-72h vs 72-144h)
    # Mark broad post-alarm universe: within 144h of ANY major alarm (abs25 OR pct10)
    bdf["in_any_alarm_144h"] = (
        (bdf["hrs_since_abs25"] <= 144.0)
        | (bdf["hrs_since_pct10"] <= 144.0)
    ).fillna(False).astype(int)

    # 5. Build 2 matched control sets for ALL in_any_alarm_144h breakouts:
    #    (a) alarm_nonbreak_ctrl: 1:2 random active coins at EXACT SAME entry_ms without a 1H break +-48h
    #    (b) same_coin_rand_ctrl: 1:2 same-coin, same-split, +-30d random longs (ex break +-48h)
    # Preload symbol 1H active intervals from universe_manifest + 1H close prices for instant stop calculation
    print("Building matched controls (alarm_nonbreak_ctrl & same_coin_rand_ctrl)...")
    sym_1h_close: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    sym_break_ms: dict[str, np.ndarray] = {
        str(s): g["entry_ms"].to_numpy(np.int64) for s, g in bdf.groupby("symbol")
    }
    m632_syms = sorted(man[man["pool"] == "main632"].index.tolist())
    # Index active symbols at each unique post-alarm entry_ms using 1H npz
    post_alarm_df = bdf[bdf["in_any_alarm_144h"] == 1].copy()
    needed_ms_set = set(post_alarm_df["entry_ms"].to_numpy(np.int64).tolist())
    ms_to_active_syms: dict[int, list[tuple[str, float]]] = {t: [] for t in needed_ms_set}

    for sym in m632_syms:
        z1 = np.load(SHARED / "data_1h" / f"{sym}.npz")
        cm1 = z1["ts"].astype(np.int64) + H1_MS
        c1 = z1["close"].astype(np.float64)
        keep = (cm1 >= IS_START_MS) & (cm1 < OOS_END_MS - 4 * H1_MS)
        cm1, c1 = cm1[keep], c1[keep]
        sym_1h_close[sym] = (cm1, c1)
        if len(cm1) == 0:
            continue
        # Fast lookup for needed post-alarm timestamps
        idx_map = {int(t): float(px) for t, px in zip(cm1, c1) if int(t) in needed_ms_set and np.isfinite(px)}
        for t, px in idx_map.items():
            ms_to_active_syms[t].append((sym, px))

    rng = np.random.default_rng(20261126)
    ctrl_rows: list[dict[str, Any]] = []
    day30_ms = 30 * 24 * H1_MS
    excl_ms = 48 * H1_MS

    for r in post_alarm_df.itertuples(index=False):
        sym = str(r.symbol)
        ems = int(r.entry_ms)
        sp_name = str(r.split)
        rk_frac = float(r.risk_pct) / 100.0
        bid = str(r.break_id)

        # (a) alarm_nonbreak_ctrl: 2 random active coins at EXACT SAME ems that had NO breakout +-48h
        pool_now = ms_to_active_syms.get(ems, [])
        if pool_now:
            cand_nonbrk: list[tuple[str, float]] = []
            for cs, cpx in pool_now:
                if cs == sym:
                    continue
                b_arr = sym_break_ms.get(cs)
                if b_arr is not None and len(b_arr) and np.any(np.abs(b_arr - ems) <= excl_ms):
                    continue
                cand_nonbrk.append((cs, cpx))
            if cand_nonbrk:
                picks_idx = rng.choice(len(cand_nonbrk), size=min(2, len(cand_nonbrk)), replace=False)
                for p_i, idx_p in enumerate(picks_idx):
                    cs, cpx = cand_nonbrk[int(idx_p)]
                    tick = float(man.loc[cs, "tick"])
                    dec = int(man.loc[cs, "dec"])
                    ep = lt.align_tick(cpx, tick, dec, "round")
                    sp = lt.align_tick(ep * (1.0 - rk_frac), tick, dec, "floor")
                    rk = ep - sp
                    if ep > 2.0 * tick and sp > tick and rk >= tick * (1.0 - 1e-7):
                        ctrl_rows.append({
                            "ctrl_id": f"anb_{bid}_{p_i}",
                            "matched_break_id": bid,
                            "kind": "alarm_nonbreak_ctrl",
                            "symbol": cs,
                            "split": sp_name,
                            "entry_ms": ems,
                            "entry_px": ep,
                            "stop_px": sp,
                            "risk": rk,
                            "risk_pct": r.risk_pct,
                        })

        # (b) same_coin_rand_ctrl: 2 random timestamps on SAME symbol within same split +-30d
        cm1, c1 = sym_1h_close[sym]
        sp_lo = IS_START_MS if sp_name == "IS" else OOS_START_MS
        sp_hi = (OOS_START_MS - 4 * H1_MS) if sp_name == "IS" else (OOS_END_MS - 4 * H1_MS)
        lo_t = max(sp_lo, ems - day30_ms)
        hi_t = min(sp_hi, ems + day30_ms)
        c_mask = (cm1 >= lo_t) & (cm1 <= hi_t)
        c_ts = cm1[c_mask]
        c_pxs = c1[c_mask]
        if len(c_ts):
            b_arr = sym_break_ms.get(sym, np.empty(0, dtype=np.int64))
            if len(b_arr):
                d_min = np.min(np.abs(c_ts[:, None] - b_arr[None, :]), axis=1)
                ok = d_min >= excl_ms
                c_ts, c_pxs = c_ts[ok], c_pxs[ok]
            if len(c_ts):
                picks_idx = rng.choice(len(c_ts), size=min(2, len(c_ts)), replace=False)
                tick = float(man.loc[sym, "tick"])
                dec = int(man.loc[sym, "dec"])
                for p_i, idx_p in enumerate(picks_idx):
                    t_c, p_c = int(c_ts[int(idx_p)]), float(c_pxs[int(idx_p)])
                    ep = lt.align_tick(p_c, tick, dec, "round")
                    sp = lt.align_tick(ep * (1.0 - rk_frac), tick, dec, "floor")
                    rk = ep - sp
                    if ep > 2.0 * tick and sp > tick and rk >= tick * (1.0 - 1e-7):
                        ctrl_rows.append({
                            "ctrl_id": f"scr_{bid}_{p_i}",
                            "matched_break_id": bid,
                            "kind": "same_coin_rand_ctrl",
                            "symbol": sym,
                            "split": sp_name,
                            "entry_ms": t_c,
                            "entry_px": ep,
                            "stop_px": sp,
                            "risk": rk,
                            "risk_pct": r.risk_pct,
                        })

    cdf = pd.DataFrame(ctrl_rows)
    bdf.to_parquet(HERE / "all_1h_breaks_aligned.parquet", index=False)
    cdf.to_parquet(HERE / "post_alarm_controls.parquet", index=False)
    pd.DataFrame(alarm_summary).to_csv(HERE / "alarm_tier_counts.csv", index=False)

    print(f"\nDone Step 1 in {time.time() - t0:.2f}s.")
    print(f"Total clean deduped 1H breakouts: {len(bdf)} (IS={(bdf['split']=='IS').sum()}, OOS={(bdf['split']=='OOS').sum()})")
    print("\n=== POST-ALARM 1H BREAKOUT COUNTS BY TIER & WINDOW ===")
    for tname in ("abs25", "abs40", "abs50q", "pct10", "pct15", "pct12q"):
        col = f"hrs_since_{tname}"
        row_txt = [f"  {tname:7s}:"]
        for wh in (24, 48, 72, 144):
            n_is = int(((bdf["split"] == "IS") & (bdf[col] <= wh)).sum())
            n_oos = int(((bdf["split"] == "OOS") & (bdf[col] <= wh)).sum())
            row_txt.append(f"<={wh:3d}h: IS={n_is:4d}/OOS={n_oos:4d}")
        print(" | ".join(row_txt))
    print("\nNo-alarm ordinary breakouts (in_any_alarm_144h==0):",
          f"IS={int(((bdf['split']=='IS')&(bdf['in_any_alarm_144h']==0)).sum())},",
          f"OOS={int(((bdf['split']=='OOS')&(bdf['in_any_alarm_144h']==0)).sum())}")
    print("Controls built:", cdf.groupby(["kind", "split"]).size().to_dict())


if __name__ == "__main__":
    main()

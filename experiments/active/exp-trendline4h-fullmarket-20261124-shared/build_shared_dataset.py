"""Step 0: Build the shared cleaned full-market 632-coin 5m/1H/4H + 680-coin 1H/4H dataset,
V1.9 4H trendlines, 1H/4H event ledgers, 4H breadth panels, funding index, and Phase 3/4 indexes.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-trendline4h-fullmarket-20261124-shared/build_shared_dataset.py
"""
from __future__ import annotations

import gzip
import json
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import lib_trendline as lt

CFG = json.loads((HERE / "config.json").read_text())

DIR_5M = HERE / "data_5m"
DIR_1H = HERE / "data_1h"
DIR_4H = HERE / "data_4h"
DIR_FUND = HERE / "funding_index"
for _d in (DIR_5M, DIR_1H, DIR_4H, DIR_FUND):
    _d.mkdir(parents=True, exist_ok=True)

P_PREHOLDOUT = ROOT / "data/crypto/market/kline_preholdout_binance_um5m/series"
P_FEB2022 = ROOT / "data/research/cloud_close_binance_feb2022_daily"
P_BREADTH_TARGETS = ROOT / "data/crypto/market/breadth_rebound_targets_20261107"
P_RECENT_0923 = ROOT / "data/crypto/market/research-spike_v128_recent_20260923/series"
P_OCT_1031 = ROOT / "data/crypto/market/binance_um5m_20260923_20261031/series"
P_RAW_FAPI = ROOT / "data/research/cloud_close_november_prices/raw_fapi"

P_COHORT_40 = ROOT / "data/research/cloud_close_archive_cohort/symbols"
P_NOV_SUP_8 = ROOT / "data/research/cloud_close_november_supplemental/symbols"

P_FUND_MONTHLY = ROOT / "data/research/cloud_close_funding_pressure_20261109/monthly"
P_FUND_PRESSURE_API = ROOT / "data/research/cloud_close_funding_pressure_20261109/funding_api"
P_FUND_API = ROOT / "data/research/cloud_close_funding_ledger_20261109/funding_api"
FUND_API_ROOTS = (P_FUND_PRESSURE_API, P_FUND_API)

EXCLUDE_NON_CRYPTO = set(CFG["excluded_non_standard_crypto"])
MDT_CRYPTO_DELIVERY_MS = int(CFG["special_truncation_rules"]["MDTUSDT"]["delivery_cutoff_ms"])
OPEN_MAX_DELIVERY_MS = 4_000_000_000_000


def _read_csv_ohlcv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, usecols=["ts", "open", "high", "low", "close", "volume"])
    df["ts"] = df["ts"].astype(np.int64)
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = df[col].astype(np.float64)
    return df


def _read_raw_fapi_dir(sym_dir: Path) -> pd.DataFrame:
    rows: list[tuple[int, float, float, float, float, float]] = []
    for jf in sorted(sym_dir.glob("*.json.gz")):
        with gzip.open(jf, "rt", encoding="utf-8") as f:
            arr = json.load(f)
        for item in arr:
            rows.append((
                int(item[0]),
                float(item[1]),
                float(item[2]),
                float(item[3]),
                float(item[4]),
                float(item[5]),
            ))
    if not rows:
        return pd.DataFrame(columns=["ts", "open", "high", "low", "close", "volume"])
    return pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])


def compute_delivery_cutoff(row: dict[str, Any]) -> int | None:
    """Return strict delivery cutoff ms for SETTLING crypto contracts, else None."""
    sym = str(row["symbol"])
    if sym == "MDTUSDT":
        return MDT_CRYPTO_DELIVERY_MS
    cutoffs: list[int] = []
    for prefix in ("archive", "current"):
        status = str(row.get(f"{prefix}_status", ""))
        ctype = str(row.get(f"{prefix}_contractType", ""))
        d_ms = int(row.get(f"{prefix}_deliveryDate_ms", OPEN_MAX_DELIVERY_MS))
        if status == "SETTLING" and ctype == "PERPETUAL" and d_ms < OPEN_MAX_DELIVERY_MS:
            cutoffs.append(d_ms)
    return min(cutoffs) if cutoffs else None


def _process_main632_symbol(task: tuple[dict[str, Any], str]) -> dict[str, Any]:
    """Worker: splice, clean, aggregate, and persist one main632 symbol."""
    meta, preholdout_fname = task
    sym = str(meta["symbol"])
    delivery_cutoff_ms = compute_delivery_cutoff(meta)

    frames: list[pd.DataFrame] = []
    sources_used: list[str] = []

    # 1. Preholdout 5m archive (through 2026-04-30)
    f_pre = P_PREHOLDOUT / preholdout_fname
    if f_pre.exists():
        frames.append(_read_csv_ohlcv(f_pre))
        sources_used.append("preholdout_um5m")

    # 2. Feb 2022 daily patch (43 coins) — chronologically placed right after preholdout
    for pf in sorted(P_FEB2022.glob(f"{sym}-5m-*.csv.gz")):
        frames.append(_read_csv_ohlcv(pf))
        sources_used.append("feb2022_patch")

    # 3. SOLUSDT 2022-02 & 2022-04 gap patches from breadth_rebound_targets_20261107
    if sym == "SOLUSDT":
        for fn in ("SOLUSDT-20220225-20220301.csv.gz", "SOLUSDT-20220331-20220403.csv.gz"):
            sp = P_BREADTH_TARGETS / fn
            if sp.exists():
                frames.append(_read_csv_ohlcv(sp))
                sources_used.append(f"breadth_patch:{fn}")

    # 4. Recent 2025-11-15 .. 2026-09-23 (skip post-delisting relisted MDTUSDT!)
    f_rec = P_RECENT_0923 / f"{sym}.csv.gz"
    if f_rec.exists() and sym != "MDTUSDT":
        frames.append(_read_csv_ohlcv(f_rec))
        sources_used.append("recent_20260923")

    # 5. 2026-09-23 .. 2026-10-31 (626 alts; skip MDTUSDT TradFi relist!)
    f_oct = P_OCT_1031 / f"{sym}.csv.gz"
    if f_oct.exists() and sym != "MDTUSDT":
        frames.append(_read_csv_ohlcv(f_oct))
        sources_used.append("um5m_20260923_1031")

    # 6. Official raw_fapi 2026-09-23 .. 2026-11-08 (517 active coins incl. 6 majors; skip MDTUSDT!)
    d_fapi = P_RAW_FAPI / sym
    overlap_max_rel_diff = 0.0
    raw_fapi_overlap_bars = 0
    if d_fapi.is_dir() and sym != "MDTUSDT":
        df_fapi = _read_raw_fapi_dir(d_fapi)
        if not df_fapi.empty:
            # Measure close price consistency against ALL prior frames merged (not only frames[-1])
            if frames:
                prev_all = pd.concat([fr[["ts", "close"]] for fr in frames], ignore_index=True).drop_duplicates("ts", keep="last")
                merged_chk = prev_all.merge(df_fapi[["ts", "close"]].drop_duplicates("ts"), on="ts", suffixes=("_prev", "_fapi"))
                if not merged_chk.empty:
                    raw_fapi_overlap_bars = len(merged_chk)
                    rel = np.abs(merged_chk["close_prev"] - merged_chk["close_fapi"]) / np.maximum(merged_chk["close_fapi"], 1e-12)
                    overlap_max_rel_diff = float(np.max(rel))
            frames.append(df_fapi)
            sources_used.append("raw_fapi_nov")

    if not frames:
        raise RuntimeError(f"No 5m data found for {sym}")

    full = pd.concat(frames, ignore_index=True)
    # Deduplicate by ts keeping later higher-priority source
    full = full.drop_duplicates("ts", keep="last").sort_values("ts").reset_index(drop=True)

    # Filter valid OHLC and 5m grid alignment
    valid_mask = (
        (full["ts"] % lt.M5_MS == 0)
        & np.isfinite(full["open"])
        & np.isfinite(full["high"])
        & np.isfinite(full["low"])
        & np.isfinite(full["close"])
        & np.isfinite(full["volume"])
        & (full["open"] > 0.0)
        & (full["high"] > 0.0)
        & (full["low"] > 0.0)
        & (full["close"] > 0.0)
    )
    rows_invalid_dropped = int((~valid_mask).sum())
    full = full[valid_mask].reset_index(drop=True)

    # Strict deliveryDate truncation for SETTLING contracts
    rows_post_delivery_dropped = 0
    if delivery_cutoff_ms is not None:
        keep_mask = full["ts"] < delivery_cutoff_ms
        rows_post_delivery_dropped = int((~keep_mask).sum())
        full = full[keep_mask].reset_index(drop=True)

    ts5 = full["ts"].to_numpy(np.int64)
    o5 = full["open"].to_numpy(np.float64)
    h5 = np.maximum(full["high"].to_numpy(np.float64), np.maximum(o5, full["close"].to_numpy(np.float64)))
    c5 = full["close"].to_numpy(np.float64)
    l5 = np.minimum(full["low"].to_numpy(np.float64), np.minimum(o5, c5))
    v5 = full["volume"].to_numpy(np.float64)

    # Clean zombies:
    #   (a) Strip trailing contiguous zero-vol flat zombie bars
    #   (b) Strip leading contiguous pre-listing zero-vol flat zombie bars (8 relisted coins)
    #   (c) Drop multi-day delisting/suspension zero-vol flat runs >= 24h (e.g. ICPUSDT 82.6d),
    #       strictly preserving all short exchange-maintenance pauses (<24h; max observed 95m)
    ts5, o5, h5, l5, c5, v5, stripped_tail_zombie = lt.strip_trailing_zombie_bars(ts5, o5, h5, l5, c5, v5)
    ts5, o5, h5, l5, c5, v5, stripped_lead_zombie = lt.strip_leading_zombie_bars(ts5, o5, h5, l5, c5, v5)
    ts5, o5, h5, l5, c5, v5, dropped_susp_zombie = lt.drop_long_suspension_zombie_runs(
        ts5, o5, h5, l5, c5, v5, min_run_bars=288,
    )
    mid_zero_vol_preserved = int(np.sum((v5 == 0.0) & (h5 == l5)))

    # Strict aggregation 5m -> 1H (12/12) -> 4H (4/4)
    ts1, o1, h1, l1, c1, v1 = lt.aggregate_bars_strict(ts5, o5, h5, l5, c5, v5, lt.M5_MS, lt.H1_MS)
    ts4, o4, h4, l4, c4, v4 = lt.aggregate_bars_strict(ts1, o1, h1, l1, c1, v1, lt.H1_MS, lt.H4_MS)

    tick, dec = lt.infer_tick_and_dec(l5 if len(l5) else l1)

    np.savez_compressed(DIR_5M / f"{sym}.npz", ts=ts5, open=o5, high=h5, low=l5, close=c5, volume=v5)
    np.savez_compressed(DIR_1H / f"{sym}.npz", ts=ts1, open=o1, high=h1, low=l1, close=c1, volume=v1)
    np.savez_compressed(DIR_4H / f"{sym}.npz", ts=ts4, open=o4, high=h4, low=l4, close=c4, volume=v4)

    gaps_5m = lt.find_internal_gaps(ts5, lt.M5_MS)
    gaps_1h = lt.find_internal_gaps(ts1, lt.H1_MS)
    gap_rows: list[dict[str, Any]] = []
    for tf, gl in (("5m", gaps_5m), ("1H", gaps_1h)):
        for g in gl:
            gap_rows.append({
                "symbol": sym,
                "pool": "main632",
                "timeframe": tf,
                **g,
            })

    # Load and persist funding for this symbol (monthly + pressure/funding_api + ledger/funding_api)
    f_times, f_rates, f_months = lt.load_symbol_funding(sym, P_FUND_MONTHLY, FUND_API_ROOTS)
    if len(f_times):
        np.savez_compressed(DIR_FUND / f"{sym}.npz", times=f_times, rates=f_rates)

    manifest = {
        "symbol": sym,
        "pool": "main632",
        "archive_status": str(meta["archive_status"]),
        "current_status": str(meta["current_status"]),
        "current_contractType": str(meta["current_contractType"]),
        "onboard_ms": int(meta["archive_onboardDate_ms"]),
        "delivery_cutoff_ms": int(delivery_cutoff_ms) if delivery_cutoff_ms is not None else -1,
        "active_start_ms": int(ts5[0]) if len(ts5) else -1,
        "active_end_ms": int(ts5[-1]) if len(ts5) else -1,
        "n_5m": len(ts5),
        "n_1h": len(ts1),
        "n_4h": len(ts4),
        "rows_invalid_dropped": rows_invalid_dropped,
        "rows_post_delivery_dropped": rows_post_delivery_dropped,
        "stripped_lead_zombie_5m": stripped_lead_zombie,
        "stripped_tail_zombie_5m": stripped_tail_zombie,
        "dropped_suspension_zombie_5m": dropped_susp_zombie,
        "stripped_tail_zombie_1h": 0,
        "dropped_suspension_zombie_1h": 0,
        "mid_zero_vol_preserved_5m": mid_zero_vol_preserved,
        "n_gaps_5m": len(gaps_5m),
        "n_gaps_1h": len(gaps_1h),
        "raw_fapi_overlap_bars": raw_fapi_overlap_bars,
        "raw_fapi_overlap_max_rel_diff": round(overlap_max_rel_diff, 8),
        "tick": tick,
        "dec": dec,
        "funding_events": len(f_times),
        "funding_months": len(f_months),
        "sources_used": "|".join(sources_used),
    }
    return {
        "manifest": manifest,
        "gaps": gap_rows,
        "funding_months": sorted(f_months),
    }


def _process_supplemental48_symbol(task: tuple[str, str, str]) -> dict[str, Any]:
    """Worker: load, zombie-clean, audit, aggregate 4H, and persist one supplemental 1H coin (29 delisted + 19 new 2026)."""
    sym, pool, src_root_str = task
    sym_dir = Path(src_root_str) / sym
    z = np.load(sym_dir / "quotes.npz")
    ts1 = z["clock"].astype(np.int64)
    px = z["prices"].astype(np.float64)
    order = np.argsort(ts1)
    ts1 = ts1[order]
    px = px[order]
    _, uniq_idx = np.unique(ts1, return_index=True)
    ts1 = ts1[uniq_idx]
    px = px[uniq_idx]

    o1, h1, l1, c1 = px[:, 0], px[:, 1], px[:, 2], px[:, 3]
    valid = (
        (ts1 % lt.H1_MS == 0)
        & np.isfinite(o1) & np.isfinite(h1) & np.isfinite(l1) & np.isfinite(c1)
        & (o1 > 0.0) & (h1 > 0.0) & (l1 > 0.0) & (c1 > 0.0)
    )
    ts1, o1, h1, l1, c1 = ts1[valid], o1[valid], h1[valid], l1[valid], c1[valid]
    h1 = np.maximum(h1, np.maximum(o1, c1))
    l1 = np.minimum(l1, np.minimum(o1, c1))

    # Strip post-delisting flat zombie tails & >=24h constant-price suspension segments (e.g. AERGOUSDT 470h)
    ts1, o1, h1, l1, c1, stripped_lead_1h, stripped_tail_1h, dropped_susp_1h = lt.clean_1h_zombie_bars(
        ts1, o1, h1, l1, c1, min_suspension_bars=24,
    )
    v1 = np.full(len(ts1), np.nan, dtype=np.float64)

    ts4, o4, h4, l4, c4, v4 = lt.aggregate_bars_strict(ts1, o1, h1, l1, c1, v1, lt.H1_MS, lt.H4_MS)
    tick, dec = lt.infer_tick_and_dec(l1)

    np.savez_compressed(DIR_1H / f"{sym}.npz", ts=ts1, open=o1, high=h1, low=l1, close=c1, volume=v1)
    np.savez_compressed(DIR_4H / f"{sym}.npz", ts=ts4, open=o4, high=h4, low=l4, close=c4, volume=v4)

    gaps_1h = lt.find_internal_gaps(ts1, lt.H1_MS)
    gap_rows = [{"symbol": sym, "pool": pool, "timeframe": "1H", **g} for g in gaps_1h]

    f_times, f_rates, f_months = lt.load_symbol_funding(sym, P_FUND_MONTHLY, FUND_API_ROOTS)
    if len(f_times):
        np.savez_compressed(DIR_FUND / f"{sym}.npz", times=f_times, rates=f_rates)

    manifest = {
        "symbol": sym,
        "pool": pool,
        "archive_status": "SETTLING" if pool == "delisted29" else "TRADING",
        "current_status": "SETTLING" if pool == "delisted29" else "TRADING",
        "current_contractType": "PERPETUAL",
        "onboard_ms": int(ts1[0]) if len(ts1) else -1,
        "delivery_cutoff_ms": int(ts1[-1] + lt.H1_MS) if pool == "delisted29" and len(ts1) else -1,
        "active_start_ms": int(ts1[0]) if len(ts1) else -1,
        "active_end_ms": int(ts1[-1]) if len(ts1) else -1,
        "n_5m": 0,
        "n_1h": len(ts1),
        "n_4h": len(ts4),
        "rows_invalid_dropped": int((~valid).sum()),
        "rows_post_delivery_dropped": stripped_lead_1h + stripped_tail_1h + dropped_susp_1h,
        "stripped_lead_zombie_5m": 0,
        "stripped_tail_zombie_5m": 0,
        "dropped_suspension_zombie_5m": 0,
        "stripped_tail_zombie_1h": stripped_tail_1h,
        "dropped_suspension_zombie_1h": dropped_susp_1h,
        "mid_zero_vol_preserved_5m": 0,
        "n_gaps_5m": 0,
        "n_gaps_1h": len(gaps_1h),
        "raw_fapi_overlap_bars": 0,
        "raw_fapi_overlap_max_rel_diff": 0.0,
        "tick": tick,
        "dec": dec,
        "funding_events": len(f_times),
        "funding_months": len(f_months),
        "sources_used": f"cohort_1h:{Path(src_root_str).parent.name}",
    }
    return {
        "manifest": manifest,
        "gaps": gap_rows,
        "funding_months": sorted(f_months),
    }


def _extract_v19_worker(task: tuple[str, str]) -> dict[str, Any]:
    """Worker: run V1.9 4H trendline + 1H/4H event extraction for one symbol."""
    sym, pool = task
    z1 = np.load(DIR_1H / f"{sym}.npz")
    z4 = np.load(DIR_4H / f"{sym}.npz")
    ts1, o1, h1, l1, c1 = z1["ts"], z1["open"], z1["high"], z1["low"], z1["close"]
    ts4, o4, h4, l4, c4 = z4["ts"], z4["open"], z4["high"], z4["low"], z4["close"]
    line_rows, ev1_rows, ev4_rows, has_line_4h = lt.extract_symbol_v19_structures(
        sym, pool, ts1, o1, h1, l1, c1, ts4, o4, h4, l4, c4,
    )
    # 4H close returns (for cross-sectional market surge / volatility indicators in Phase 2)
    ret4 = np.full(len(c4), np.nan, dtype=np.float64)
    if len(c4) > 1:
        contig = np.diff(ts4) == lt.H4_MS
        ret4[1:] = np.where(contig, c4[1:] / c4[:-1] - 1.0, np.nan)
    return {
        "symbol": sym,
        "pool": pool,
        "line_rows": line_rows,
        "ev1_rows": ev1_rows,
        "ev4_rows": ev4_rows,
        "ts4": ts4,
        "has_line_4h": has_line_4h,
        "ret4": ret4,
    }


def build_breadth_panel(
    v19_results: list[dict[str, Any]],
    ev4_df: pd.DataFrame,
    pool_filter: set[str],
    btc_4h_df: pd.DataFrame,
) -> pd.DataFrame:
    """Build 4H cross-sectional breadth panel with active counts, lined counts, events & market stats."""
    active_counts: dict[int, int] = {}
    lined_counts: dict[int, int] = {}
    ret4_by_ts: dict[int, list[float]] = {}

    for item in v19_results:
        if item["pool"] not in pool_filter:
            continue
        ts4 = item["ts4"]
        hl = item["has_line_4h"]
        ret4 = item["ret4"]
        for t, has_l, r in zip(ts4, hl, ret4):
            t_close = int(t) + lt.H4_MS
            active_counts[t_close] = active_counts.get(t_close, 0) + 1
            if has_l:
                lined_counts[t_close] = lined_counts.get(t_close, 0) + 1
            if np.isfinite(r):
                ret4_by_ts.setdefault(t_close, []).append(float(r))

    all_close_ts = sorted(active_counts.keys())
    panel = pd.DataFrame({"confirmed_ms": np.array(all_close_ts, dtype=np.int64)})
    panel["candle_ms"] = panel["confirmed_ms"] - lt.H4_MS
    panel["n_active_coins"] = [active_counts[t] for t in all_close_ts]
    panel["n_lined_coins"] = [lined_counts.get(t, 0) for t in all_close_ts]

    # Cross-sectional 4H return median & equal-weight mean (winsorized at +-50% against data glitches)
    med_ret4 = []
    mean_ret4 = []
    for t in all_close_ts:
        rs = ret4_by_ts.get(t)
        if rs:
            arr = np.clip(np.asarray(rs, dtype=np.float64), -0.5, 0.5)
            med_ret4.append(float(np.median(arr)))
            mean_ret4.append(float(np.mean(arr)))
        else:
            med_ret4.append(np.nan)
            mean_ret4.append(np.nan)
    panel["mkt_med_ret_4h"] = med_ret4
    panel["mkt_ew_ret_4h"] = mean_ret4

    # Aggregate 4H trendline events by confirmed_ms (unique symbol per 4H bar per category)
    sub_ev = ev4_df[ev4_df["pool"].isin(pool_filter)]
    if not sub_ev.empty:
        grp = sub_ev.groupby("confirmed_ms")
        agg_df = pd.DataFrame({
            "confirmed_ms": grp["confirmed_ms"].first().to_numpy(np.int64),
            "n_touch": grp.apply(lambda g: g.loc[g["is_touch"], "symbol"].nunique(), include_groups=False).to_numpy(np.int64),
            "n_first_touch": grp.apply(lambda g: g.loc[g["is_first_touch"], "symbol"].nunique(), include_groups=False).to_numpy(np.int64),
            "n_break_close": grp.apply(lambda g: g.loc[g["is_break_close"], "symbol"].nunique(), include_groups=False).to_numpy(np.int64),
            "n_break_2bar": grp.apply(lambda g: g.loc[g["is_2bar_break"], "symbol"].nunique(), include_groups=False).to_numpy(np.int64),
            "n_contact": grp["symbol"].nunique().to_numpy(np.int64),
            "n_first_contact": grp.apply(lambda g: g.loc[g["is_first_contact"], "symbol"].nunique(), include_groups=False).to_numpy(np.int64),
        })
        panel = panel.merge(agg_df, on="confirmed_ms", how="left")
    for col in ("n_touch", "n_first_touch", "n_break_close", "n_break_2bar", "n_contact", "n_first_contact"):
        if col not in panel.columns:
            panel[col] = 0
        panel[col] = panel[col].fillna(0).astype(np.int64)

    # Normalized ratios
    act = np.maximum(panel["n_active_coins"].to_numpy(float), 1.0)
    lin = panel["n_lined_coins"].to_numpy(float)
    for base_col in ("touch", "first_touch", "break_close", "break_2bar", "contact", "first_contact"):
        cnt = panel[f"n_{base_col}"].to_numpy(float)
        panel[f"pct_active_{base_col}"] = cnt / act
        panel[f"pct_lined_{base_col}"] = np.where(lin >= 10.0, cnt / np.maximum(lin, 1.0), np.nan)

    # Causal market state covariates for Phase 2 Surge-Control matching (24h ret, 30d trend, 7d vol)
    # Reindex onto an exact uniform 4H grid before rolling so gaps can never compress lookback windows.
    panel = panel.sort_values("confirmed_ms").reset_index(drop=True)
    if not panel.empty:
        full_grid = np.arange(
            int(panel["confirmed_ms"].iat[0]),
            int(panel["confirmed_ms"].iat[-1]) + lt.H4_MS,
            lt.H4_MS,
            dtype=np.int64,
        )
        ew_s = pd.Series(panel["mkt_ew_ret_4h"].to_numpy(float), index=panel["confirmed_ms"].to_numpy(np.int64)).reindex(full_grid)
        log_ew = np.log1p(np.clip(ew_s.to_numpy(float), -0.95, 5.0))
        ret24 = np.expm1(pd.Series(log_ew, index=full_grid).rolling(6, min_periods=6).sum())
        tr30 = np.expm1(pd.Series(log_ew, index=full_grid).rolling(180, min_periods=120).sum())
        vol7 = ew_s.rolling(42, min_periods=30).std()
        cm_idx = panel["confirmed_ms"].to_numpy(np.int64)
        panel["mkt_ret_24h"] = ret24.reindex(cm_idx).to_numpy(float)
        panel["mkt_trend_30d"] = tr30.reindex(cm_idx).to_numpy(float)
        panel["mkt_vol_7d"] = vol7.reindex(cm_idx).to_numpy(float)
    else:
        panel["mkt_ret_24h"] = np.nan
        panel["mkt_trend_30d"] = np.nan
        panel["mkt_vol_7d"] = np.nan

    # Merge BTC 4H close, BTC 4H cloud, BTC 24h ret, BTC 30d trend, BTC 7d vol
    btc = btc_4h_df.copy()
    panel = panel.merge(btc, on="confirmed_ms", how="left")
    return panel


def build_phase34_indexes(
    manifest_df: pd.DataFrame,
    v19_results: list[dict[str, Any]],
) -> None:
    """Build BTC regime 1H index and exact America/New_York 09:30-11:30 US-open calendar for Phase 3/4."""
    del manifest_df, v19_results
    # 1. BTC 1H + 4H causal cloud & regime index
    z1 = np.load(DIR_1H / "BTCUSDT.npz")
    z4 = np.load(DIR_4H / "BTCUSDT.npz")
    ts1, c1 = z1["ts"], z1["close"]
    ts4, c4 = z4["ts"], z4["close"]
    e20_1h = lt.compute_segmented_ema(ts1, c1, lt.H1_MS, 20)
    e50_1h = lt.compute_segmented_ema(ts1, c1, lt.H1_MS, 50)
    e20_4h = lt.compute_segmented_ema(ts4, c4, lt.H4_MS, 20)
    e50_4h = lt.compute_segmented_ema(ts4, c4, lt.H4_MS, 50)

    cm4 = ts4 + lt.H4_MS
    btc4 = pd.DataFrame({
        "confirmed_ms": cm4,
        "btc_4h_close": c4,
        "btc_4h_ema20": e20_4h,
        "btc_4h_ema50": e50_4h,
        "btc_4h_bull": e20_4h > e50_4h,
    })
    # Compute gap-safe BTC returns/trend/vol on an exact uniform 4H grid (never bridge across gaps!)
    btc_grid = np.arange(int(cm4[0]), int(cm4[-1]) + lt.H4_MS, lt.H4_MS, dtype=np.int64)
    btc_c_grid = pd.Series(c4, index=cm4).reindex(btc_grid)
    btc_ret4_grid = btc_c_grid / btc_c_grid.shift(1) - 1.0
    btc4["btc_ret_24h"] = (btc_c_grid / btc_c_grid.shift(6) - 1.0).reindex(cm4).to_numpy(float)
    btc4["btc_trend_30d"] = (btc_c_grid / btc_c_grid.shift(180) - 1.0).reindex(cm4).to_numpy(float)
    btc4["btc_vol_7d"] = btc_ret4_grid.rolling(42, min_periods=30).std().reindex(cm4).to_numpy(float)
    btc4.to_parquet(HERE / "btc_regime_4h.parquet", index=False)

    btc1 = pd.DataFrame({
        "candle_ms": ts1,
        "confirmed_ms": ts1 + lt.H1_MS,
        "btc_1h_open": z1["open"],
        "btc_1h_high": z1["high"],
        "btc_1h_low": z1["low"],
        "btc_1h_close": c1,
        "btc_1h_ema20": e20_1h,
        "btc_1h_ema50": e50_1h,
        "btc_1h_bull": e20_1h > e50_1h,
    })
    btc1["h4_boundary_ms"] = (btc1["confirmed_ms"] // lt.H4_MS) * lt.H4_MS
    btc1 = btc1.merge(
        btc4[["confirmed_ms", "btc_4h_bull", "btc_trend_30d", "btc_vol_7d"]].rename(columns={"confirmed_ms": "h4_boundary_ms"}),
        on="h4_boundary_ms",
        how="left",
    )
    btc1.to_parquet(HERE / "btc_regime_1h.parquet", index=False)

    # 2. Exact America/New_York 09:30-11:30 calendar (2020-03-01 .. 2026-11-08)
    ny_tz = ZoneInfo("America/New_York")
    utc_tz = ZoneInfo("UTC")
    dates = pd.date_range("2020-03-01", "2026-11-08", freq="D")
    cal_rows: list[dict[str, Any]] = []
    etf_launch_date = pd.Timestamp("2024-01-11")
    for d in dates:
        ny_open = pd.Timestamp(year=d.year, month=d.month, day=d.day, hour=9, minute=30, tz=ny_tz)
        ny_end = pd.Timestamp(year=d.year, month=d.month, day=d.day, hour=11, minute=30, tz=ny_tz)
        utc_open = ny_open.tz_convert(utc_tz)
        utc_end = ny_end.tz_convert(utc_tz)
        open_ms = round(utc_open.timestamp() * 1000)
        end_ms = round(utc_end.timestamp() * 1000)
        cal_rows.append({
            "ny_date": d.strftime("%Y-%m-%d"),
            "weekday": int(d.dayofweek),
            "is_weekday": bool(d.dayofweek < 5),
            "is_dst": bool(ny_open.dst().total_seconds() != 0),
            "utc_offset_hours": float(ny_open.utcoffset().total_seconds() / 3600.0),
            "us_open_0930_ms": open_ms,
            "us_open_1130_ms": end_ms,
            "us_open_0930_utc": utc_open.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "etf_era": "post_etf" if d >= etf_launch_date else "pre_etf",
            "split": "OOS" if open_ms >= lt.OOS_START_MS and open_ms < lt.OOS_END_MS else ("IS" if open_ms >= lt.IS_START_MS and open_ms < lt.OOS_START_MS else "POST_OOS"),
        })
    pd.DataFrame(cal_rows).to_parquet(HERE / "us_open_calendar_ny.parquet", index=False)


def main() -> int:
    t0 = time.time()
    workers = min(9, os.cpu_count() or 4)
    print(f"=== Step 0: Building Full-Market Shared Cleaned Dataset (workers={workers}) ===", flush=True)

    # 1. Load official contract classification (632 main crypto perpetuals)
    cls_df = pd.read_csv(ROOT / CFG["contract_classification_csv"])
    assert len(cls_df) == 632, f"Expected 632 contracts, got {len(cls_df)}"
    assert not (set(cls_df["symbol"]) & EXCLUDE_NON_CRYPTO), "Excluded symbols unexpectedly present"

    preholdout_map: dict[str, str] = {}
    for fp in P_PREHOLDOUT.iterdir():
        m = re.match(r"^binance_um_(.+)_5m_\d+\.csv$", fp.name)
        if m:
            preholdout_map[m.group(1)] = fp.name

    main_tasks = [(row, preholdout_map[row["symbol"]]) for row in cls_df.to_dict("records")]

    # Supplemental 48 (29 early delisted + 19 new 2026)
    sup19_df = pd.read_csv(ROOT / CFG["supplemental_evidence_csv"])
    sup19_set = set(sup19_df["symbol"])
    cohort40_syms = sorted(os.listdir(P_COHORT_40))
    nov_sup8_syms = sorted(os.listdir(P_NOV_SUP_8))
    sup_tasks: list[tuple[str, str, str]] = []
    for sym in cohort40_syms:
        pool = "new2026_19" if sym in sup19_set else "delisted29"
        sup_tasks.append((sym, pool, str(P_COHORT_40)))
    for sym in nov_sup8_syms:
        sup_tasks.append((sym, "new2026_19", str(P_NOV_SUP_8)))
    assert len(sup_tasks) == 48, f"Expected 48 supplemental symbols, got {len(sup_tasks)}"

    print(f"1. Splicing & cleaning {len(main_tasks)} main 5m coins + {len(sup_tasks)} supplemental 1H coins...", flush=True)
    manifests: list[dict[str, Any]] = []
    all_gaps: list[dict[str, Any]] = []
    funding_cov: dict[str, list[str]] = {}

    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_process_main632_symbol, t) for t in main_tasks]
        futs.extend(ex.submit(_process_supplemental48_symbol, t) for t in sup_tasks)
        for done, fut in enumerate(as_completed(futs), start=1):
            res = fut.result()
            m = res["manifest"]
            manifests.append(m)
            all_gaps.extend(res["gaps"])
            if res["funding_months"]:
                funding_cov[m["symbol"]] = res["funding_months"]
            if done % 150 == 0 or done == len(futs):
                print(f"   Cleaned {done}/{len(futs)} symbols ({time.time() - t0:.1f}s)", flush=True)

    manifest_df = pd.DataFrame(manifests).sort_values(["pool", "symbol"]).reset_index(drop=True)
    manifest_df.to_csv(HERE / "universe_manifest.csv", index=False)
    (HERE / "funding_coverage.json").write_text(json.dumps(funding_cov, indent=2, ensure_ascii=False))

    gap_df = pd.DataFrame(all_gaps)
    if not gap_df.empty:
        gap_df["gap_start_utc"] = pd.to_datetime(gap_df["gap_start_ms"], unit="ms", utc=True).dt.strftime("%Y-%m-%d %H:%M UTC")
        gap_df["gap_end_utc"] = pd.to_datetime(gap_df["gap_end_ms"], unit="ms", utc=True).dt.strftime("%Y-%m-%d %H:%M UTC")
        gap_df = gap_df.sort_values(["pool", "timeframe", "symbol", "gap_start_ms"]).reset_index(drop=True)
    gap_df.to_csv(HERE / "gap_audit.csv", index=False)

    # Verify MDTUSDT truncation, relist pre-onboard zombie stripping, delisted29 zombie stripping & 2022-04 gap audit
    mdt_row = manifest_df[manifest_df["symbol"] == "MDTUSDT"].iloc[0]
    assert int(mdt_row["active_end_ms"]) < MDT_CRYPTO_DELIVERY_MS, f"MDTUSDT leaked past {MDT_CRYPTO_DELIVERY_MS}!"
    btcst_row = manifest_df[manifest_df["symbol"] == "BTCSTUSDT"].iloc[0]
    assert int(btcst_row["active_end_ms"]) < 1616000000000, "BTCSTUSDT post-delisting flat tail was not stripped!"
    pump_row = manifest_df[manifest_df["symbol"] == "PUMPUSDT"].iloc[0]
    assert int(pump_row["stripped_lead_zombie_5m"]) >= 2500, "PUMPUSDT pre-listing zombie bars not stripped!"
    icp_row = manifest_df[manifest_df["symbol"] == "ICPUSDT"].iloc[0]
    assert int(icp_row["dropped_suspension_zombie_5m"]) >= 20000, "ICPUSDT 82d suspension zombie bars not dropped!"
    aergo_row = manifest_df[manifest_df["symbol"] == "AERGOUSDT"].iloc[0]
    assert int(aergo_row["dropped_suspension_zombie_1h"]) >= 400, "AERGOUSDT 470h suspension zombie run not dropped!"

    apr2022_gaps = gap_df[
        (gap_df["timeframe"] == "5m")
        & (gap_df["gap_start_ms"] >= 1648684800000)  # 2022-03-31
        & (gap_df["gap_end_ms"] <= 1649030400000)    # 2022-04-04
        & (gap_df["missing_bars"] >= 100)
    ]
    feb2022_gaps = gap_df[
        (gap_df["timeframe"] == "5m")
        & (gap_df["gap_start_ms"] >= 1645747200000)  # 2022-02-25
        & (gap_df["gap_end_ms"] <= 1646179200000)    # 2022-03-02
        & (gap_df["missing_bars"] >= 100)
    ]
    print(
        f"   Audit check: total={len(manifest_df)} (main632={(manifest_df.pool=='main632').sum()}, "
        f"delisted29={(manifest_df.pool=='delisted29').sum()}, new2026_19={(manifest_df.pool=='new2026_19').sum()}), "
        f"MDTUSDT end={pd.Timestamp(int(mdt_row['active_end_ms']), unit='ms', tz='UTC')}, "
        f"lead_zombie_5m={int(manifest_df['stripped_lead_zombie_5m'].sum())}, "
        f"susp_zombie_5m={int(manifest_df['dropped_suspension_zombie_5m'].sum())}, "
        f"tail_zombie_1h={int(manifest_df['stripped_tail_zombie_1h'].sum())}, "
        f"susp_zombie_1h={int(manifest_df['dropped_suspension_zombie_1h'].sum())}, "
        f"Feb2022 large 5m gaps={len(feb2022_gaps)}, Apr2022 large 5m gaps={len(apr2022_gaps)} "
        f"(SOL in Apr2022 gaps? {'SOLUSDT' in set(apr2022_gaps['symbol'])})",
        flush=True,
    )

    # 2. Extract V1.9 4H trendlines + 1H/4H events across all 680 symbols
    print(f"2. Extracting V1.9 4H trendlines & 1H/4H events across {len(manifest_df)} symbols...", flush=True)
    t_v19 = time.time()
    v19_tasks = [(str(r.symbol), str(r.pool)) for r in manifest_df.itertuples(index=False)]
    v19_results: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_extract_v19_worker, t) for t in v19_tasks]
        for done, fut in enumerate(as_completed(futs), start=1):
            v19_results.append(fut.result())
            if done % 150 == 0 or done == len(futs):
                print(f"   V1.9 extracted {done}/{len(futs)} ({time.time() - t_v19:.1f}s)", flush=True)

    lines_all = pd.DataFrame([r for item in v19_results for r in item["line_rows"]])
    ev1_all = pd.DataFrame([r for item in v19_results for r in item["ev1_rows"]])
    ev4_all = pd.DataFrame([r for item in v19_results for r in item["ev4_rows"]])

    lines_all = lines_all.sort_values(["symbol", "known_ms", "a_ms"]).reset_index(drop=True)
    ev1_all = ev1_all.sort_values(["confirmed_ms", "symbol", "event_id"]).reset_index(drop=True)
    ev4_all = ev4_all.sort_values(["confirmed_ms", "symbol", "line_id"]).reset_index(drop=True)

    lines_all.to_parquet(HERE / "v19_lines_all680.parquet", index=False)
    lines_all[lines_all["pool"] == "main632"].to_parquet(HERE / "v19_lines_main632.parquet", index=False)
    ev1_all.to_parquet(HERE / "v19_events_1h_all680.parquet", index=False)
    ev1_all[ev1_all["pool"] == "main632"].to_parquet(HERE / "v19_events_1h_main632.parquet", index=False)
    ev4_all.to_parquet(HERE / "v19_events_4h_all680.parquet", index=False)
    ev4_all[ev4_all["pool"] == "main632"].to_parquet(HERE / "v19_events_4h_main632.parquet", index=False)

    # 3. Build Phase 3/4 indexes (incl. BTC 4H regime)
    print("3. Building BTC regime, 4H breadth panels & Phase 3/4 NY US-open calendar...", flush=True)
    build_phase34_indexes(manifest_df, v19_results)
    btc4_df = pd.read_parquet(HERE / "btc_regime_4h.parquet")

    panel_632 = build_breadth_panel(v19_results, ev4_all, {"main632"}, btc4_df)
    panel_680 = build_breadth_panel(v19_results, ev4_all, {"main632", "delisted29", "new2026_19"}, btc4_df)
    panel_632.to_parquet(HERE / "breadth_4h_panel_main632.parquet", index=False)
    panel_680.to_parquet(HERE / "breadth_4h_panel_all680.parquet", index=False)

    audit = {
        "elapsed_sec": round(time.time() - t0, 2),
        "universe_counts": manifest_df["pool"].value_counts().to_dict(),
        "total_symbols": len(manifest_df),
        "excluded_non_crypto_verified": sorted(EXCLUDE_NON_CRYPTO),
        "settling_truncated_coins": int((manifest_df["delivery_cutoff_ms"] > 0).sum()),
        "total_post_delivery_rows_dropped": int(manifest_df["rows_post_delivery_dropped"].sum()),
        "total_lead_zombie_5m_stripped": int(manifest_df["stripped_lead_zombie_5m"].sum()),
        "total_tail_zombie_5m_stripped": int(manifest_df["stripped_tail_zombie_5m"].sum()),
        "total_suspension_zombie_5m_dropped": int(manifest_df["dropped_suspension_zombie_5m"].sum()),
        "total_tail_zombie_1h_stripped": int(manifest_df["stripped_tail_zombie_1h"].sum()),
        "total_suspension_zombie_1h_dropped": int(manifest_df["dropped_suspension_zombie_1h"].sum()),
        "total_mid_maint_zero_vol_5m_preserved": int(manifest_df["mid_zero_vol_preserved_5m"].sum()),
        "raw_fapi_overlap_checked_coins": int((manifest_df["raw_fapi_overlap_bars"] > 0).sum()),
        "max_raw_fapi_overlap_rel_diff": float(manifest_df["raw_fapi_overlap_max_rel_diff"].max()),
        "mdt_usdt_check": {
            "delivery_cutoff_ms": MDT_CRYPTO_DELIVERY_MS,
            "active_end_ms": int(mdt_row["active_end_ms"]),
            "active_end_utc": pd.Timestamp(int(mdt_row["active_end_ms"]), unit="ms", tz="UTC").strftime("%Y-%m-%d %H:%M UTC"),
            "rows_post_delivery_dropped": int(mdt_row["rows_post_delivery_dropped"]),
        },
        "gap_audit": {
            "total_5m_gaps": int((gap_df["timeframe"] == "5m").sum()) if len(gap_df) else 0,
            "total_1h_gaps": int((gap_df["timeframe"] == "1H").sum()) if len(gap_df) else 0,
            "feb2022_large_5m_gaps_remaining": len(feb2022_gaps),
            "apr2022_large_5m_gaps_count": len(apr2022_gaps),
            "apr2022_large_5m_gap_symbols": sorted(apr2022_gaps["symbol"].unique().tolist()),
        },
        "v19_counts": {
            "lines_main632": int((lines_all["pool"] == "main632").sum()),
            "lines_all680": len(lines_all),
            "confirmed_4h_breaks_main632": int(lines_all.loc[lines_all["pool"] == "main632", "is_4h_break"].sum()),
            "confirmed_4h_breaks_all680": int(lines_all["is_4h_break"].sum()),
            "events_1h_main632": int((ev1_all["pool"] == "main632").sum()),
            "events_1h_all680": len(ev1_all),
            "events_4h_main632": int((ev4_all["pool"] == "main632").sum()),
            "events_4h_all680": len(ev4_all),
        },
        "funding_coverage": {
            "symbols_with_funding_records": len(funding_cov),
            "total_symbol_months_covered": sum(len(v) for v in funding_cov.values()),
        },
    }
    (HERE / "cleaning_audit.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False))
    print(f"\n=== Step 0 Complete in {time.time() - t0:.1f}s! ===", flush=True)
    print(json.dumps(audit["v19_counts"], indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

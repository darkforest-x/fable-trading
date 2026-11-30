"""Causal six-MA compression breakout followed by first retest hold / bounce rejection.

Tests ``retest_reject`` across 5m and 15m timeframes (both long and short) over the top-100 monthly
Binance USDT-M universe (2023-01 to 2026-10) using NautilusTrader 1.231.0 under OKX Lv1 fees
(maker 0.02%, taker 0.05%, zero slippage). Compares fixed 2R/3R/5R maker targets and a 1R-breakeven
+ current-timeframe EMA20 close trailing exit against matched random entries.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from decimal import Decimal
import json
import math
from pathlib import Path
import time
import warnings
import zlib

import numpy as np
import pandas as pd

from yoyo.evaluation import ma6_knot_breakout_v1 as k1
from yoyo.evaluation import market_sync_shock as mss
from yoyo.evaluation import squeeze_breakout_v1 as sb
from yoyo.layers.l3_backtest import nautilus_independent as ni
from yoyo.layers.l3_backtest import nautilus_stop_schedule as ns

REPO = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = REPO / "experiments/active/exp-ma6-retest-rejection-20261117-v1/config.json"

MIN_5M_MS = 300_000
MAX_DEGENERATE_RATIO = 1e-6


def load_config(path: Path = DEFAULT_CONFIG) -> dict:
    return json.loads(path.read_text())


def _resolve_dir(raw: str) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (REPO / p)


def _read_5m_file(path: Path, start_ms: int, end_ms: int, cols: list[str]) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=cols)
    df = pd.read_csv(path, usecols=cols)
    df = df.loc[(df["ts"] >= start_ms) & (df["ts"] + MIN_5M_MS <= end_ms)].copy()
    return df


def load_merged_5m(symbol: str, base_dir: Path, tail_dir: Path, start_ms: int, end_ms: int) -> pd.DataFrame:
    """Load and merge base + tail 5m OHLCV series with overlap close integrity check."""
    cols = ["ts", "open", "high", "low", "close", "volume"]
    base = _read_5m_file(base_dir / f"{symbol}.csv.gz", start_ms, end_ms, cols)
    tail = _read_5m_file(tail_dir / f"{symbol}.csv.gz", start_ms, end_ms, cols)
    if base.empty and tail.empty:
        return pd.DataFrame(columns=cols)
    if not base.empty and not tail.empty:
        ov = base[["ts", "close"]].merge(tail[["ts", "close"]], on="ts", suffixes=("_b", "_t"))
        if not ov.empty:
            rel = np.abs(ov["close_b"] - ov["close_t"]) / np.maximum(ov["close_b"], 1e-12)
            max_rel = float(rel.max())
            if max_rel > 1e-7:
                raise ValueError(f"{symbol}: base/tail overlap close mismatch max_rel={max_rel}")
        raw = pd.concat([base, tail], ignore_index=True)
    else:
        raw = base if not base.empty else tail

    ok = (
        (raw["open"] > 0) & (raw["high"] > 0) & (raw["low"] > 0) & (raw["close"] > 0)
        & (raw["volume"] >= 0)
        & (raw["high"] >= raw[["open", "close", "low"]].max(axis=1))
        & (raw["low"] <= raw[["open", "close", "high"]].min(axis=1))
    )
    return raw.loc[ok].drop_duplicates("ts", keep="last").sort_values("ts").reset_index(drop=True)


def infer_tick(prices: np.ndarray) -> tuple[float, int]:
    """Infer smallest decimal tick 10^-d matching prices within 1e-5 tick."""
    px = np.asarray(prices, dtype=float)
    px = px[np.isfinite(px) & (px > 0)]
    if not len(px):
        return 1e-4, 4
    for d in range(0, 10):
        scale = 10 ** d
        err = float(np.max(np.abs(px * scale - np.rint(px * scale))))
        if err <= 1e-5:
            return float(Decimal(10) ** (-d)), d
    return 1e-9, 9


def round_to_tick(value: float, tick: float, decimals: int) -> float:
    return round(float(np.rint(value / tick) * tick), decimals)


def _symbol_monthly_daily_qv(args: tuple[str, Path, Path, int, int]) -> tuple[str, pd.Series | None]:
    sym, base_dir, tail_dir, start_ms, end_ms = args
    cols = ["ts", "open", "high", "low", "close", "volume"]
    raw = load_merged_5m(sym, base_dir, tail_dir, start_ms, end_ms)
    if raw.empty:
        return sym, None
    day = pd.to_datetime(raw["ts"].to_numpy(np.int64) // 86_400_000 * 86_400_000, unit="ms")
    s = (raw["close"] * raw["volume"]).groupby(day).sum()
    return sym, s


def build_or_load_universe(cfg: dict, cache_path: Path, workers: int = 8) -> dict[str, list[str]]:
    """Build or load cached top-N monthly universe from merged base+tail quote volume."""
    if cache_path.exists():
        return json.loads(cache_path.read_text())

    data_cfg = cfg["data"]
    base_dir = _resolve_dir(data_cfg["base_5m_series"])
    tail_dir = _resolve_dir(data_cfg["tail_5m_series"])
    leaders = set(data_cfg.get("leaders", ["BTCUSDT", "ETHUSDT"]))
    excluded = leaders | set(mss.STABLE)

    all_syms = sorted(
        ({p.name[:-7] for p in base_dir.glob("*.csv.gz")} | {p.name[:-7] for p in tail_dir.glob("*.csv.gz")})
        - excluded
    )
    start_ts = pd.Timestamp(data_cfg["start"])
    end_ts = pd.Timestamp(data_cfg["end"])
    fetch_start_ms = int((start_ts - pd.DateOffset(months=1)).value // 10**6)
    end_ms = int(end_ts.value // 10**6)

    daily: dict[str, pd.Series] = {}
    tasks = [(s, base_dir, tail_dir, fetch_start_ms, end_ms) for s in all_syms]
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for sym, s in ex.map(_symbol_monthly_daily_qv, tasks, chunksize=8):
                if s is not None and not s.empty:
                    daily[sym] = s
    else:
        for t in tasks:
            sym, s = _symbol_monthly_daily_qv(t)
            if s is not None and not s.empty:
                daily[sym] = s

    table = pd.DataFrame(daily)
    medians = table.groupby(table.index.to_period("M")).median()
    size = int(data_cfg["monthly_top_n"])
    universe: dict[str, list[str]] = {}
    for month in pd.period_range(start_ts.tz_convert(None).to_period("M"), end_ts.tz_convert(None).to_period("M"), freq="M"):
        prior = month - 1
        if prior not in medians.index:
            continue
        ranked = medians.loc[prior].dropna().sort_values(ascending=False)
        universe[str(month)] = list(ranked.index[:size])

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(universe, indent=2) + "\n")
    return universe


def prepare_tf_features(raw_5m: pd.DataFrame, tf_min: int, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame] | None:
    """Compute OHLCV bars and strictly causal features for ``tf_min`` (5 or 15).

    Features depend ONLY on bars ``<= j``:
      - six_mas (SMA/EMA 20/60/120), ATR(14) Wilder EWM
      - past_width, past_flips use shift(1).rolling(dense_len)
      - qv_med uses shift(1).rolling(active_lookback_tf).median()
      - htf_stack uses only higher-timeframe bars whose close <= current bar close
    """
    bars = k1.bars_from(raw_5m, 5, tf_min)
    if bars.empty or len(bars) < sb.READY + 20:
        return None
    htf_min = k1.HTF[tf_min]
    htf_bars = k1.bars_from(raw_5m, 5, htf_min)
    htf_up, htf_down = k1.htf_stack(bars.index.to_numpy(), tf_min, htf_bars, htf_min)
    f = k1.features(bars, htf_up, htf_down)

    rule = cfg["rule"]
    lookback = max(20, int(rule["active_lookback"]) * 5 // tf_min)
    qv = bars["close"] * bars["volume"]
    qv_med = qv.shift(1).rolling(lookback, min_periods=lookback).median()
    f["qv_ratio"] = qv / qv_med
    f["ready"] = k1.ready_mask(f).fillna(False)
    return bars, f


def detect_tf_candidates(
    bars: pd.DataFrame,
    f: pd.DataFrame,
    tf_min: int,
    cfg: dict,
    tick: float,
    tick_dec: int,
) -> list[dict]:
    """Find causal compression-breakout + first pullback hold / bounce rejection signals.

    Returns candidate dicts indexed at decision bar ``j`` (all fields computable at bar ``j`` close).
    """
    rule = cfg["rule"]
    mid_w = float(rule["knot_mid"]["max_width_atr"])
    mid_flips = float(rule["knot_mid"]["min_flips"])
    tight_w = float(rule["knot_tight"]["max_width_atr"])
    tight_flips = float(rule["knot_tight"]["min_flips"])
    win_lo, win_hi = int(rule["retest_window_bars"][0]), int(rule["retest_window_bars"][1])
    touch_tol = float(rule["touch_atr_tol"])
    stop_buf = float(rule["stop_atr_buffer"])
    min_rf = float(rule["min_risk_frac"])
    max_rf = float(rule["max_risk_frac"])
    active_ratio = float(rule["active_qv_ratio"])

    o = f["open"].to_numpy(float)
    h = f["high"].to_numpy(float)
    l = f["low"].to_numpy(float)
    c = f["close"].to_numpy(float)
    atr = f["atr"].to_numpy(float)
    rope_hi = f["rope_hi"].to_numpy(float)
    rope_lo = f["rope_lo"].to_numpy(float)
    seg = f["seg"].to_numpy(np.int64)
    past_w = f["past_width"].to_numpy(float)
    past_fl = f["past_flips"].to_numpy(float)
    qv_ratio = f["qv_ratio"].to_numpy(float)
    close_pos = f["close_pos"].fillna(0.5).to_numpy(float)
    htf_up = f["htf_up"].to_numpy(bool)
    htf_down = f["htf_down"].to_numpy(bool)
    ready = f["ready"].to_numpy(bool)
    break_long = f["break_long"].fillna(False).to_numpy(bool)
    break_short = f["break_short"].fillna(False).to_numpy(bool)
    ts_open = bars.index.to_numpy(np.int64)

    n = len(bars)
    knot_mid_mask = ready & np.isfinite(past_w) & np.isfinite(past_fl) & (past_w <= mid_w) & (past_fl >= mid_flips)

    raw_hits: dict[tuple[int, int], dict] = {}
    break_indices = np.flatnonzero(knot_mid_mask & (break_long | break_short))
    for b in break_indices:
        # Note: a bar cannot satisfy both break_long and break_short simultaneously since rope_hi >= rope_lo.
        side = 1 if break_long[b] else -1
        is_tight = bool((past_w[b] <= tight_w) and (past_fl[b] >= tight_flips))
        is_active = bool(np.isfinite(qv_ratio[b]) and (qv_ratio[b] >= active_ratio))
        b_seg = seg[b]

        max_j = min(n - 1, b + win_hi)
        for j in range(b + 1, max_j + 1):
            if seg[j] != b_seg + (j - b) or not ready[j]:
                break
            if not (np.isfinite(rope_hi[j]) and np.isfinite(rope_lo[j]) and np.isfinite(atr[j]) and atr[j] > 0):
                break
            # Invalidation: close strictly crosses back past the opposite boundary of the 6-MA ribbon.
            if side == 1 and c[j] < rope_lo[j]:
                break
            if side == -1 and c[j] > rope_hi[j]:
                break
            if j - b < win_lo:
                continue

            if side == 1:
                touched = l[j] <= rope_hi[j] + touch_tol * atr[j]
                rejected = (c[j] > rope_hi[j]) and ((c[j] > o[j]) or (close_pos[j] >= 0.55))
            else:
                touched = h[j] >= rope_lo[j] - touch_tol * atr[j]
                rejected = (c[j] < rope_lo[j]) and ((c[j] < o[j]) or (close_pos[j] <= 0.45))

            if not (touched and rejected):
                continue

            raw_stop = (
                min(l[j], rope_lo[j]) - stop_buf * atr[j]
                if side == 1
                else max(h[j], rope_hi[j]) + stop_buf * atr[j]
            )
            stop_px = round_to_tick(raw_stop, tick, tick_dec)
            if stop_px <= tick:
                break
            risk = side * (c[j] - stop_px)
            risk_frac = risk / c[j]
            if not (min_rf <= risk_frac <= max_rf and risk >= tick * (1.0 - 1e-7)):
                break

            row = {
                "tf_min": int(tf_min),
                "break_i": int(b),
                "signal_i": int(j),
                "side": int(side),
                "close_ms": int(ts_open[j]) + tf_min * 60_000,
                "entry_px": float(c[j]),
                "stop_px": float(stop_px),
                "risk": float(risk),
                "risk_frac": float(risk_frac),
                "risk_atr": float(risk / atr[j]),
                "retest_lag": int(j - b),
                "arm_mid": True,
                "arm_tight": is_tight,
                "arm_active": is_active,
                "arm_htf": bool(htf_up[j] if side == 1 else htf_down[j]),
            }
            # Keep most recent breakout if two breakouts ever trigger on the same rejection bar.
            raw_hits[(int(j), int(side))] = row
            break

    return [raw_hits[k] for k in sorted(raw_hits)]


def _split_contiguous_chunks(raw_5m: pd.DataFrame) -> tuple[list[pd.DataFrame], dict[int, tuple[int, int]]]:
    """Split gap-free 5m series into contiguous chunks; map open ts_ms -> (chunk_id, pos)."""
    if raw_5m.empty:
        return [], {}
    ts = raw_5m["ts"].to_numpy(np.int64)
    breaks = np.flatnonzero(np.diff(ts) != MIN_5M_MS) + 1
    bounds = np.concatenate(([0], breaks, [len(raw_5m)]))
    chunks: list[pd.DataFrame] = []
    pos_map: dict[int, tuple[int, int]] = {}
    for a, b in zip(bounds[:-1], bounds[1:]):
        if b - a < 3:
            continue
        cid = len(chunks)
        ch = raw_5m.iloc[a:b].reset_index(drop=True)
        chunks.append(ch)
        ch_ts = ch["ts"].to_numpy(np.int64)
        for p, t in enumerate(ch_ts):
            pos_map[int(t)] = (cid, p)
    return chunks, pos_map


def _merge_active_windows(intervals: list[tuple[int, int]], max_idx: int, merge_gap: int = 50) -> list[tuple[int, int]]:
    if not intervals:
        return []
    padded = sorted((max(0, a - 2), min(max_idx, b + 2)) for a, b in intervals)
    merged: list[list[int]] = [[padded[0][0], padded[0][1]]]
    for a, b in padded[1:]:
        if a <= merged[-1][1] + merge_gap:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def _run_nautilus_unique_pool(
    chunks: list[pd.DataFrame],
    e20_maps: dict[int, dict[int, float]],
    unique_reqs: list[dict],
    symbol: str,
    tick: float,
    tick_dec: int,
    cfg: dict,
) -> dict[str, dict[str, dict]]:
    """Run all unique (tf_min, chunk_id, exec_pos, side, stop_px) trades once per exit mode."""
    targets = [float(x) for x in cfg["exits"]["fixed_targets_r"]]
    trail_arm = str(cfg["exits"]["trail_arm"])
    breakeven_r = float(cfg["exits"]["breakeven_r"])
    maker = float(cfg["costs"]["maker_fee"])
    taker = float(cfg["costs"]["taker_fee"])

    exit_modes = [f"tp_{int(r) if r.is_integer() else r}r" for r in targets] + [trail_arm]
    results: dict[str, dict[str, dict]] = {m: {} for m in exit_modes}
    if not unique_reqs:
        return results

    by_chunk: dict[int, list[dict]] = {}
    for req in unique_reqs:
        by_chunk.setdefault(req["chunk_id"], []).append(req)

    policies = {
        f"tp_{int(r) if r.is_integer() else r}r": ni.ExitPolicy(
            trail_arm_r=1e12,
            opposite_hour_exit=False,
            round_trip_cost=0.0,
            fixed_target_r=r,
            intrabar_path="OHLC",
            monotone_segments=True,
            fill_maker_fee=maker,
            fill_taker_fee=taker,
        )
        for r in targets
    }

    for cid, reqs in by_chunk.items():
        ch = chunks[cid]
        windows = _merge_active_windows([(r["exec_pos"], r["end_pos"] + 1) for r in reqs], len(ch))
        for w_start, w_end in windows:
            sub = ch.iloc[w_start:w_end].reset_index(drop=True)
            win_reqs = [r for r in reqs if w_start <= r["exec_pos"] and r["end_pos"] < w_end - 1]
            if not win_reqs:
                continue

            close_ms = sub["ts"].to_numpy(np.int64) + MIN_5M_MS
            close_idx = pd.to_datetime(close_ms, unit="ms", utc=True).as_unit("ns")
            frame = pd.DataFrame(
                {
                    "open": sub["open"].to_numpy(float).round(tick_dec),
                    "high": sub["high"].to_numpy(float).round(tick_dec),
                    "low": sub["low"].to_numpy(float).round(tick_dec),
                    "close": sub["close"].to_numpy(float).round(tick_dec),
                },
                index=close_idx,
            )

            rows = []
            for r in win_reqs:
                ei = int(r["exec_pos"] - w_start)
                end_i = int(r["end_pos"] - w_start)
                epx = float(frame["close"].iloc[ei])
                stop_px = float(r["stop_px"])
                risk = float(r["side"] * (epx - stop_px))
                rows.append(
                    {
                        "trade_id": r["uid"],
                        "entry_i": ei,
                        "side": int(r["side"]),
                        "entry": epx,
                        "stop": stop_px,
                        "risk": risk,
                        "end_i": end_i,
                        "schedule": f"m{r['tf_min']}",
                        "risk_frac": float(risk / epx),
                    }
                )
            entries_df = pd.DataFrame(rows)
            risk_frac_by_uid = {r["trade_id"]: r["risk_frac"] for r in rows}

            atr_dummy = np.full(len(frame), np.nan)
            hour_dummy = np.zeros(len(frame))
            native_cols = ["trade_id", "entry_i", "side", "entry", "stop", "risk", "end_i"]
            for mode, policy in policies.items():
                tdf, fdf, _ = ni.run_native(
                    frame,
                    atr_dummy,
                    hour_dummy,
                    entries_df[native_cols],
                    policy,
                    tick=tick,
                    symbol=symbol,
                    execution_minutes=5,
                    entry_order_mode="market",
                    batch_bars=25_000,
                )
                exit_phase_map = {}
                for fr in fdf.loc[fdf["phase"] != "entry"].itertuples():
                    exit_phase_map[str(fr.trade_id)] = "timeout" if str(fr.phase) == "0" else str(fr.phase)
                for tr in tdf.itertuples():
                    tid = str(tr.trade_id)
                    results[mode][tid] = {
                        "exit_reason": exit_phase_map.get(tid, str(tr.reason)),
                        "hold_bars_5m": int(tr.exit_i - tr.entry_i),
                        "gross_r": float(tr.gross_r),
                        "fee_r": float(tr.fee_r),
                        "net_r": float(tr.net_r),
                        "net_bp": float(tr.net_notional_bp),
                        "ambiguous": int(tr.ambiguous),
                        "exit_px": float(tr.exit_price),
                    }

            needed_tfs = sorted({r["tf_min"] for r in win_reqs})
            schedules: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
            close_ns = frame.index.asi8
            for tf in needed_tfs:
                e20_m = e20_maps[tf]
                vals = np.array([e20_m.get(int(t), np.nan) for t in close_ms], dtype=float)
                ok = np.isfinite(vals) & (vals > 0)
                idx = np.flatnonzero(ok).astype(np.int64)
                # Contiguous 5m window guarantees regular schedule bars; expiry allows 2x bar spacing.
                grace_ns = (2 * tf * 60) * 1_000_000_000
                schedules[f"m{tf}"] = (idx, vals[idx], close_ns[idx] + grace_ns)

            sched_cols = ["trade_id", "entry_i", "side", "entry", "stop", "schedule", "end_i"]
            sdf, _ = ns.run_schedule(
                frame,
                entries_df[sched_cols],
                schedules,
                tick=tick,
                symbol=symbol,
                taker=taker,
                maker=maker,
                batch_bars=25_000,
                execution_minutes=5,
                breakeven_r=breakeven_r,
                arm_schedule_on_be=True,
            )
            for sr in sdf.itertuples():
                tid = str(sr.trade_id)
                rf = risk_frac_by_uid[tid]
                gross_r = (float(sr.gross_bp) / 1e4) / rf
                fee_r = (float(sr.fee_bp) / 1e4) / rf
                net_r = (float(sr.net_bp) / 1e4) / rf
                results[trail_arm][tid] = {
                    "exit_reason": str(sr.exit_reason),
                    "hold_bars_5m": int(sr.exit_i - sr.entry_i),
                    "gross_r": float(gross_r),
                    "fee_r": float(fee_r),
                    "net_r": float(net_r),
                    "net_bp": float(sr.net_bp),
                    "ambiguous": 0,
                    "exit_px": float(sr.exit_px),
                }
    return results


def process_symbol(args: tuple[str, list[str], dict]) -> tuple[str, pd.DataFrame, dict]:
    """Scan signals, draw matched controls, and execute Nautilus once per unique trade setup."""
    symbol, allowed_months_list, cfg = args
    allowed_months = set(allowed_months_list)
    data_cfg = cfg["data"]
    rule = cfg["rule"]
    base_dir = _resolve_dir(data_cfg["base_5m_series"])
    tail_dir = _resolve_dir(data_cfg["tail_5m_series"])
    warmup_ms = int(pd.Timestamp(data_cfg["warmup_start"]).value // 10**6)
    start_ms = int(pd.Timestamp(data_cfg["start"]).value // 10**6)
    end_ms = int(pd.Timestamp(data_cfg["end"]).value // 10**6)

    raw_5m = load_merged_5m(symbol, base_dir, tail_dir, warmup_ms, end_ms)
    stats = {"symbol": symbol, "bars_5m": len(raw_5m), "arm_events": 0, "unique_execs": 0, "error": ""}
    if raw_5m.empty or len(raw_5m) < sb.READY + 50:
        return symbol, pd.DataFrame(), stats

    tick, tick_dec = infer_tick(raw_5m[["open", "high", "low", "close"]].to_numpy(float))
    # Normalize raw prices cleanly to inferred tick to preserve exact close==entry agreement.
    for col in ("open", "high", "low", "close"):
        raw_5m[col] = raw_5m[col].round(tick_dec)

    chunks, pos_map = _split_contiguous_chunks(raw_5m)
    if not chunks:
        return symbol, pd.DataFrame(), stats

    max_hold_bars = int(cfg["exits"]["max_hold_bars"])
    cooldown_bars = int(rule["cooldown_bars"])
    min_rf = float(rule["min_risk_frac"])
    max_rf = float(rule["max_risk_frac"])
    vol_band = (float(cfg["controls"]["vol_band"][0]), float(cfg["controls"]["vol_band"][1]))
    n_ctrl = int(cfg["controls"]["per_signal"])
    ctrl_seed = int(cfg["controls"]["seed"])

    e20_maps: dict[int, dict[int, float]] = {}
    arm_names = list(cfg["arms"])
    # Each trade item references unique exec key ``ukey`` to share Nautilus runs across arms.
    unique_map: dict[tuple[int, int, int, int, float], dict] = {}
    pending_rows: list[dict] = []

    def register_exec(tf_min: int, cid: int, exec_pos: int, end_pos: int, side: int, stop_px: float) -> str:
        uk = (tf_min, cid, exec_pos, side, stop_px)
        if uk not in unique_map:
            uid = f"U{len(unique_map)}"
            unique_map[uk] = {
                "uid": uid,
                "tf_min": tf_min,
                "chunk_id": cid,
                "exec_pos": exec_pos,
                "end_pos": end_pos,
                "side": side,
                "stop_px": stop_px,
            }
        else:
            if end_pos > unique_map[uk]["end_pos"]:
                unique_map[uk]["end_pos"] = end_pos
        return unique_map[uk]["uid"]

    for tf_min in cfg["timeframes"]:
        tf_min = int(tf_min)
        max_hold_5m = max_hold_bars * (tf_min // 5)
        prep = prepare_tf_features(raw_5m, tf_min, cfg)
        if prep is None:
            continue
        bars, f = prep
        ts_open = bars.index.to_numpy(np.int64)
        close_ms_arr = ts_open + tf_min * 60_000
        months_arr = pd.to_datetime(close_ms_arr, unit="ms", utc=True).tz_convert(None).to_period("M").astype(str).to_numpy()
        e20_arr = f["e20"].to_numpy(float)
        e20_maps[tf_min] = {
            int(t_close): float(e_val)
            for t_close, e_val in zip(close_ms_arr, e20_arr)
            if np.isfinite(e_val) and e_val > 0
        }

        cands = detect_tf_candidates(bars, f, tf_min, cfg, tick, tick_dec)
        # Attach contiguous 5m execution coordinates & filter universe/horizon validity.
        valid_cands: list[dict] = []
        for cand in cands:
            c_ms = cand["close_ms"]
            if not (start_ms <= c_ms < end_ms):
                continue
            exec_open_ms = c_ms - MIN_5M_MS
            loc = pos_map.get(exec_open_ms)
            if loc is None:
                continue
            cid, exec_pos = loc
            end_pos = min(exec_pos + max_hold_5m, len(chunks[cid]) - 2)
            if end_pos <= exec_pos:
                continue
            mo = months_arr[cand["signal_i"]]
            if mo not in allowed_months:
                continue
            # Ensure schedule update covers entry_i itself.
            if c_ms not in e20_maps[tf_min]:
                continue
            cand["month"] = mo
            cand["chunk_id"] = cid
            cand["exec_pos"] = exec_pos
            cand["end_pos"] = end_pos
            cand["censored_boundary"] = int(end_pos - exec_pos < max_hold_5m)
            valid_cands.append(cand)

        if not valid_cands:
            continue
        cand_by_sig = {(r["signal_i"], r["side"]): r for r in valid_cands}

        # Precompute control candidate pools by month (only bars in ready regime with full 5m forward horizon).
        c_arr = f["close"].to_numpy(float)
        atr_arr = f["atr"].to_numpy(float)
        atr_pct = np.where(c_arr > 0, atr_arr / c_arr, np.nan)
        ready_arr = f["ready"].to_numpy(bool) & np.isfinite(atr_pct) & (atr_arr > 0) & (close_ms_arr >= start_ms) & (close_ms_arr < end_ms)

        pool_coords: dict[int, tuple[int, int, int]] = {}
        full_horizon_ok = np.zeros(len(bars), dtype=bool)
        for bi in np.flatnonzero(ready_arr):
            if int(close_ms_arr[bi]) not in e20_maps[tf_min]:
                continue
            loc = pos_map.get(int(close_ms_arr[bi]) - MIN_5M_MS)
            if loc is None:
                continue
            cid, exec_pos = loc
            if exec_pos + max_hold_5m <= len(chunks[cid]) - 2:
                pool_coords[int(bi)] = (cid, exec_pos, exec_pos + max_hold_5m)
                full_horizon_ok[bi] = True

        pool_by_month = {
            mo: np.flatnonzero(full_horizon_ok & (months_arr == mo))
            for mo in allowed_months
        }

        for arm in arm_names:
            arm_hits = [
                (r["signal_i"], r["side"])
                for r in valid_cands
                if r.get(arm, False)
            ]
            kept_pairs = sb.with_cooldown(arm_hits, cooldown=cooldown_bars)
            if not kept_pairs:
                continue
            rng = np.random.default_rng(ctrl_seed + zlib.crc32(f"{symbol}|{tf_min}|{arm}".encode()))

            for sig_i, sd in kept_pairs:
                r = cand_by_sig[(sig_i, sd)]
                stats["arm_events"] += 1
                sig_uid = register_exec(tf_min, r["chunk_id"], r["exec_pos"], r["end_pos"], sd, r["stop_px"])

                # Sample 1:2 ATR%-band matched controls in the same month.
                mo = r["month"]
                pool = pool_by_month.get(mo, np.empty(0, dtype=np.int64))
                cands_idx = sb.control_candidates(pool, atr_pct, sig_i, band=vol_band)
                ctrl_uids: list[str] = []
                if len(cands_idx) > 0:
                    perm = rng.choice(cands_idx, size=min(len(cands_idx), max(n_ctrl * 4, n_ctrl)), replace=False) if len(cands_idx) >= n_ctrl else rng.choice(cands_idx, size=n_ctrl, replace=True)
                    for cu in perm:
                        cu_int = int(cu)
                        c_px = float(c_arr[cu_int])
                        cstop = round_to_tick(c_px - sd * r["risk_atr"] * float(atr_arr[cu_int]), tick, tick_dec)
                        if cstop <= tick:
                            continue
                        crisk = sd * (c_px - cstop)
                        crf = crisk / c_px
                        if not (min_rf <= crf <= max_rf and crisk >= tick * (1.0 - 1e-7)):
                            continue
                        ccid, cexec_pos, cend_pos = pool_coords[cu_int]
                        ctrl_uids.append(register_exec(tf_min, ccid, cexec_pos, cend_pos, sd, cstop))
                        if len(ctrl_uids) == n_ctrl:
                            break
                    # Top up with replacement if valid picks < n_ctrl and at least one valid found.
                    while 0 < len(ctrl_uids) < n_ctrl:
                        ctrl_uids.append(ctrl_uids[0])

                pending_rows.append(
                    {
                        "symbol": symbol,
                        "tf_min": tf_min,
                        "arm": arm,
                        "side": sd,
                        "side_label": "long" if sd == 1 else "short",
                        "time": pd.Timestamp(r["close_ms"], unit="ms", tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "month": mo,
                        "year": mo[:4],
                        "entry_px": r["entry_px"],
                        "stop_px": r["stop_px"],
                        "risk_frac": r["risk_frac"],
                        "risk_atr": r["risk_atr"],
                        "retest_lag": r["retest_lag"],
                        "censored_boundary": r["censored_boundary"],
                        "sig_uid": sig_uid,
                        "ctrl_uids": ctrl_uids,
                    }
                )

    unique_reqs = list(unique_map.values())
    stats["unique_execs"] = len(unique_reqs)
    if not pending_rows:
        return symbol, pd.DataFrame(), stats

    exec_results = _run_nautilus_unique_pool(chunks, e20_maps, unique_reqs, symbol, tick, tick_dec, cfg)

    out_rows: list[dict] = []
    for row in pending_rows:
        suid = row["sig_uid"]
        cuids = row["ctrl_uids"]
        for mode, mode_map in exec_results.items():
            sres = mode_map.get(suid)
            if sres is None:
                continue
            cres_list = [mode_map[cu] for cu in cuids if cu in mode_map]
            ctrl_net_r = float(np.mean([x["net_r"] for x in cres_list])) if cres_list else math.nan
            ctrl_gross_r = float(np.mean([x["gross_r"] for x in cres_list])) if cres_list else math.nan
            out_rows.append(
                {
                    "symbol": row["symbol"],
                    "tf_min": row["tf_min"],
                    "arm": row["arm"],
                    "exit_mode": mode,
                    "side": row["side"],
                    "side_label": row["side_label"],
                    "time": row["time"],
                    "month": row["month"],
                    "year": row["year"],
                    "entry_px": row["entry_px"],
                    "stop_px": row["stop_px"],
                    "risk_frac": row["risk_frac"],
                    "risk_atr": row["risk_atr"],
                    "retest_lag": row["retest_lag"],
                    "censored_boundary": row["censored_boundary"],
                    "exit_reason": sres["exit_reason"],
                    "hold_bars_5m": sres["hold_bars_5m"],
                    "gross_r": sres["gross_r"],
                    "fee_r": sres["fee_r"],
                    "net_r": sres["net_r"],
                    "net_bp": sres["net_bp"],
                    "ambiguous": sres["ambiguous"],
                    "control_net_r": ctrl_net_r,
                    "control_gross_r": ctrl_gross_r,
                    "controls_valid": len(cres_list),
                }
            )

    return symbol, pd.DataFrame(out_rows), stats


def _summarize_group(g: pd.DataFrame, flips: int, seed: int) -> dict:
    has_ctrl = np.isfinite(g["control_net_r"].to_numpy(float))
    gc = g.loc[has_ctrl]
    x = (gc["net_r"] - gc["control_net_r"]).to_numpy(float)
    wins = g.loc[g["net_r"] > 0, "net_r"].sum()
    losses = -g.loc[g["net_r"] <= 0, "net_r"].sum()
    pf = float(wins / losses) if losses > 0 else (math.inf if wins > 0 else math.nan)
    sd = float(x.std(ddof=1)) if len(x) > 2 else math.nan
    t_ex = float(x.mean() / (sd / math.sqrt(len(x)))) if (np.isfinite(sd) and sd > 0) else math.nan
    p_ex = mss.month_block_sign_flip(x, gc["month"].to_numpy(), seed, flips) if len(x) else math.nan

    # Ambiguity sensitivity upper bound: recompute what net_r would be if ambiguous fixed-target bars had hit target.
    amb_mask = g["ambiguous"].to_numpy(int) > 0
    mode_str = str(g["exit_mode"].iloc[0])
    if mode_str.startswith("tp_") and amb_mask.any():
        target_r = float(mode_str.removeprefix("tp_").removesuffix("r"))
        optimistic_net_r = np.where(amb_mask, target_r - g["fee_r"].to_numpy(float), g["net_r"].to_numpy(float))
        amb_optimistic = float(optimistic_net_r.mean())
    else:
        amb_optimistic = float(g["net_r"].mean())

    top10_trimmed = float(g["net_r"].sort_values(ascending=True).iloc[:-10].mean()) if len(g) > 20 else math.nan

    return {
        "events": int(len(g)),
        "matched_events": int(len(gc)),
        "symbols": int(g["symbol"].nunique()),
        "months": int(g["month"].nunique()),
        "win_rate": float((g["net_r"] > 0).mean()),
        "target_or_flip_rate": float(g["exit_reason"].isin(["target", "flip_at_close", "flip_stop"]).mean()),
        "be_stop_rate": float((g["exit_reason"] == "be_stop").mean()),
        "stop_rate": float(g["exit_reason"].isin(["stop", "fixed_stop"]).mean()),
        "mean_gross_r": float(g["gross_r"].mean()),
        "mean_fee_r": float(g["fee_r"].mean()),
        "mean_net_r": float(g["net_r"].mean()),
        "median_net_r": float(g["net_r"].median()),
        "profit_factor": pf,
        "mean_net_bp": float(g["net_bp"].mean()),
        "median_risk_pct": float(100.0 * g["risk_frac"].median()),
        "control_net_r": float(gc["control_net_r"].mean()) if len(gc) else math.nan,
        "excess_r": float(x.mean()) if len(x) else math.nan,
        "t_excess": t_ex,
        "p_excess": p_ex,
        "ambiguous_rate": float(amb_mask.mean()),
        "mean_net_r_amb_opt": amb_optimistic,
        "mean_net_r_ex_top10": top10_trimmed,
    }


def summarize_and_save(trades: pd.DataFrame, out_dir: Path, cfg: dict, runtime_stats: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    out_dir.mkdir(parents=True, exist_ok=True)
    if trades.empty:
        empty = pd.DataFrame()
        empty.to_csv(out_dir / "summary.csv", index=False)
        empty.to_csv(out_dir / "breakdown.csv", index=False)
        trades.to_csv(out_dir / "trades.csv.gz", index=False, compression="gzip")
        (out_dir / "receipt.json").write_text(json.dumps(runtime_stats, indent=2) + "\n")
        return empty, empty

    split = pd.Timestamp(cfg["data"]["select_before"])
    flips = int(cfg["stats"]["flips"])
    seed = int(cfg["stats"]["seed"])

    t = trades.copy()
    t["period"] = np.where(pd.to_datetime(t["time"]) < split, "select", "check")

    summary_rows: list[dict] = []
    # Aggregate across both sides as well as long/short separately; also both periods and full span.
    for side_val in ("long", "short", "both"):
        sub_s = t if side_val == "both" else t.loc[t["side_label"] == side_val]
        for period_val in ("select", "check", "all"):
            sub_p = sub_s if period_val == "all" else sub_s.loc[sub_s["period"] == period_val]
            if sub_p.empty:
                continue
            for (tf_min, arm, mode), g in sub_p.groupby(["tf_min", "arm", "exit_mode"], sort=True):
                summary_rows.append(
                    {
                        "tf_min": int(tf_min),
                        "arm": str(arm),
                        "exit_mode": str(mode),
                        "side": side_val,
                        "period": period_val,
                        **_summarize_group(g, flips, seed),
                    }
                )

    summary_df = pd.DataFrame(summary_rows).sort_values(["tf_min", "arm", "exit_mode", "side", "period"]).reset_index(drop=True)

    # Breakdown by year for cross-year stability check.
    breakdown_rows: list[dict] = []
    for (tf_min, arm, mode, side_val, yr), g in t.groupby(["tf_min", "arm", "exit_mode", "side_label", "year"], sort=True):
        breakdown_rows.append(
            {
                "tf_min": int(tf_min),
                "arm": str(arm),
                "exit_mode": str(mode),
                "side": str(side_val),
                "year": str(yr),
                **_summarize_group(g, flips, seed),
            }
        )
    breakdown_df = pd.DataFrame(breakdown_rows).sort_values(["tf_min", "arm", "exit_mode", "side", "year"]).reset_index(drop=True)

    trades.to_csv(out_dir / "trades.csv.gz", index=False, compression="gzip")
    summary_df.to_csv(out_dir / "summary.csv", index=False)
    breakdown_df.to_csv(out_dir / "breakdown.csv", index=False)
    (out_dir / "receipt.json").write_text(json.dumps(runtime_stats, indent=2) + "\n")
    return summary_df, breakdown_df


def run_experiment(cfg_path: Path = DEFAULT_CONFIG, *, limit: int | None = None, workers: int = 8) -> dict:
    t0 = time.monotonic()
    cfg = load_config(cfg_path)
    exp_dir = cfg_path.resolve().parent
    universe_path = exp_dir / "universe.json"
    universe = build_or_load_universe(cfg, universe_path, workers=workers)

    sym_months: dict[str, list[str]] = {}
    for mo, syms in sorted(universe.items()):
        for s in syms:
            sym_months.setdefault(s, []).append(mo)

    symbols = sorted(sym_months)
    if limit is not None:
        symbols = symbols[:limit]
        out_dir = exp_dir / f"smoke_{limit}"
    else:
        # Longest-history symbols first (LPT scheduling) to avoid straggler tails.
        symbols = sorted(symbols, key=lambda s: (-len(sym_months[s]), s))
        out_dir = exp_dir / "results_v1"

    tasks = [(s, sym_months[s], cfg) for s in symbols]
    frames: list[pd.DataFrame] = []
    per_symbol_stats: list[dict] = []
    errors: list[dict] = []

    if workers > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(process_symbol, t): t[0] for t in tasks}
            done_cnt = 0
            for fut in as_completed(futs):
                sym = futs[fut]
                done_cnt += 1
                try:
                    _, df, st = fut.result()
                    per_symbol_stats.append(st)
                    if not df.empty:
                        frames.append(df)
                except Exception as exc:
                    errors.append({"symbol": sym, "error": repr(exc)})
                if done_cnt % 25 == 0 or done_cnt == len(tasks):
                    print(
                        f"[progress] {done_cnt}/{len(tasks)} symbols elapsed={time.monotonic() - t0:.1f}s errors={len(errors)}",
                        flush=True,
                    )
    else:
        for t in tasks:
            try:
                _, df, st = process_symbol(t)
                per_symbol_stats.append(st)
                if not df.empty:
                    frames.append(df)
            except Exception as exc:
                errors.append({"symbol": t[0], "error": repr(exc)})

    trades = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    elapsed = round(time.monotonic() - t0, 2)
    runtime_stats = {
        "experiment_id": cfg["experiment_id"],
        "limit": limit,
        "symbols_requested": len(symbols),
        "symbols_processed": len(per_symbol_stats),
        "symbols_with_trades": int(trades["symbol"].nunique()) if not trades.empty else 0,
        "trade_rows": int(len(trades)),
        "unique_execs_total": int(sum(s["unique_execs"] for s in per_symbol_stats)),
        "errors_count": len(errors),
        "errors": errors,
        "elapsed_seconds": elapsed,
    }
    summary_df, breakdown_df = summarize_and_save(trades, out_dir, cfg, runtime_stats)
    return {
        "out_dir": str(out_dir),
        "stats": runtime_stats,
        "summary": summary_df,
        "breakdown": breakdown_df,
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args()
    res = run_experiment(args.config, limit=args.limit, workers=args.workers)
    print(json.dumps(res["stats"], indent=2))
    if not res["summary"].empty:
        both_all = res["summary"].loc[(res["summary"]["side"] == "both") & (res["summary"]["period"].isin(["select", "check"]))]
        if not both_all.empty:
            cols = ["tf_min", "arm", "exit_mode", "period", "events", "win_rate", "mean_gross_r", "mean_net_r", "control_net_r", "excess_r", "p_excess"]
            print(both_all[cols].to_string(index=False))


if __name__ == "__main__":
    main()

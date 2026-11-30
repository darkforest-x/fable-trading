#!/usr/bin/env python3
"""Build fast local 5m window cache for all V1.9 4H trendline 5m wick-reclaim events + 1:2 matched controls.

Strictly causal: computes only pre-entry features (<= trigger 5m close) plus BTC 4H EMA20/50 state
from completed 4H bars, and slices contiguous 5m windows around each event & matched control so
subsequent NautilusTrader 1.231.0 single-variable stages run in seconds without re-reading 12GB CSVs.
"""
from __future__ import annotations

import concurrent.futures
from decimal import Decimal
import json
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from yoyo.monitor.trendline_break_rules import (  # noqa: E402
    FIVE_MINUTE_MS,
    FOUR_HOUR_MS,
    _Bar,
    _lines_by_contiguous_4h_segment,
)

CFG = json.loads((HERE / "config.json").read_text())
MARKET_ROOT = ROOT / "data/crypto/market"
DIR_P1 = (MARKET_ROOT / "kline_preholdout_binance_um5m/series").resolve()
DIR_P2 = (MARKET_ROOT / "kline_binance_um5m_forward_20260922/series").resolve()
DIR_P3 = (MARKET_ROOT / "binance_um5m_20260923_20261031/series").resolve()
P1_RE = re.compile(r"^binance_um_([A-Z0-9]+)_5m_\d+\.csv$")

IS_END_MS = int(pd.Timestamp(CFG["split"]["is_end_exclusive_utc"]).value // 10**6)
OOS_END_MS = int(pd.Timestamp(CFG["split"]["oos_end_inclusive_utc"]).value // 10**6)
CTRL_DRAWS = int(CFG["control"]["draws_per_signal"])
CTRL_RADIUS = int(CFG["control"]["radius_5m_bars"])
CTRL_MIN_GAP = int(CFG["control"]["min_gap_5m_bars"])
BASE_SEED = int(CFG["control"]["seed"])

PRE_BARS = 64     # 5.3h before trigger (covers 4H runup + 14-bar ATR + 20-bar volume MA)
POST_BARS = 1440  # 5 days (120h) max forward window for NautilusTrader execution
MIN_FWD_BARS = 48 # require at least 4h contiguous forward bars

CACHE_DIR = HERE / "cache_windows"
CACHE_DIR.mkdir(parents=True, exist_ok=True)


def discover_symbols() -> dict[str, list[Path]]:
    sym_files: dict[str, list[Path]] = {}
    if DIR_P1.exists():
        for f in DIR_P1.iterdir():
            m = P1_RE.match(f.name)
            if m:
                sym_files.setdefault(m.group(1), []).append(f)
    if DIR_P2.exists():
        for f in DIR_P2.iterdir():
            if f.suffix == ".csv":
                sym_files.setdefault(f.stem, []).append(f)
    if DIR_P3.exists():
        for f in DIR_P3.iterdir():
            if f.name.endswith(".csv.gz"):
                sym_files.setdefault(f.name[:-7], []).append(f)
    return sym_files


def _infer_tick(prices: np.ndarray) -> tuple[float, int]:
    sample = prices[: min(500, len(prices))]
    best_dec = 0
    for v in sample:
        if not math.isfinite(float(v)) or v <= 0:
            continue
        s = f"{float(v):.10f}".rstrip("0").rstrip(".")
        if "." in s:
            best_dec = max(best_dec, len(s.split(".")[1]))
    best_dec = min(best_dec, 8)
    tick = float(Decimal(10) ** -best_dec)
    return tick, best_dec


def load_5m_full(files: list[Path]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, int] | None:
    dfs = []
    for f in files:
        try:
            df = pd.read_csv(
                f,
                usecols=["ts", "open", "high", "low", "close", "volume"],
                dtype={"ts": "int64", "open": "float64", "high": "float64", "low": "float64", "close": "float64", "volume": "float64"},
            )
            if len(df):
                dfs.append(df)
        except Exception:
            continue
    if not dfs:
        return None
    full = pd.concat(dfs, ignore_index=True) if len(dfs) > 1 else dfs[0]
    full = full.drop_duplicates(subset=["ts"], keep="first").sort_values("ts", kind="mergesort")
    ts = full["ts"].to_numpy(np.int64)
    o = full["open"].to_numpy(np.float64)
    h = full["high"].to_numpy(np.float64)
    l = full["low"].to_numpy(np.float64)
    c = full["close"].to_numpy(np.float64)
    v = full["volume"].to_numpy(np.float64)
    valid = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h >= l) & (l > 0) & (ts <= OOS_END_MS)
    if not np.all(valid):
        ts, o, h, l, c, v = ts[valid], o[valid], h[valid], l[valid], c[valid], v[valid]
    if len(ts) < 500:
        return None
    tick, dec = _infer_tick(c)
    return ts, o, h, l, c, v, tick, dec


def aggregate_complete_4h(ts: np.ndarray, o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray) -> list[_Bar]:
    bucket = (ts // FOUR_HOUR_MS) * FOUR_HOUR_MS
    change = np.flatnonzero(bucket[1:] != bucket[:-1]) + 1
    starts = np.r_[0, change]
    ends = np.r_[change, len(ts)]
    counts = ends - starts
    bars: list[_Bar] = []
    for s, e, cnt in zip(starts, ends, counts):
        if cnt != 48:
            continue
        if ts[s] != bucket[s] or ts[e - 1] - ts[s] != 47 * FIVE_MINUTE_MS:
            continue
        bars.append(_Bar(int(bucket[s]), float(o[s]), float(h[s:e].max()), float(l[s:e].min()), float(c[e - 1])))
    return bars


def compute_btc_4h_cloud(sym_files: dict[str, list[Path]]) -> tuple[np.ndarray, np.ndarray]:
    """Return (btc_4h_close_ms, btc_4h_bear_flag) using causal EMA20 < EMA50 on completed BTC 4H bars."""
    arr = load_5m_full(sym_files["BTCUSDT"])
    if arr is None:
        return np.array([], dtype=np.int64), np.array([], dtype=np.int8)
    ts, o, h, l, c, _, _, _ = arr
    bars = aggregate_complete_4h(ts, o, h, l, c)
    closes = np.fromiter((b.close for b in bars), dtype=float, count=len(bars))
    close_ms = np.fromiter((b.time + FOUR_HOUR_MS for b in bars), dtype=np.int64, count=len(bars))
    ema20 = pd.Series(closes).ewm(span=20, adjust=False).mean().to_numpy()
    ema50 = pd.Series(closes).ewm(span=50, adjust=False).mean().to_numpy()
    bear = (ema20 < ema50).astype(np.int8)
    return close_ms, bear


def compute_atr14_series(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    n = len(c)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < 15:
        return out
    prev_c = np.r_[np.nan, c[:-1]]
    tr = np.where(np.isnan(prev_c), h - l, np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c))))
    out[13] = tr[:14].mean()
    for i in range(14, n):
        out[i] = out[i - 1] + (tr[i] - out[i - 1]) / 14.0
    return out


def contiguous_window_bounds(ts: np.ndarray, idx: int, pre: int, post: int) -> tuple[int, int]:
    lo = max(0, idx - pre)
    # Trim lo forward to stay contiguous up to idx
    if lo < idx:
        diffs = ts[lo + 1 : idx + 1] - ts[lo:idx]
        gaps = np.flatnonzero(diffs != FIVE_MINUTE_MS)
        if len(gaps):
            lo = lo + int(gaps[-1]) + 1
    hi = min(len(ts) - 1, idx + post)
    if hi > idx:
        diffs = ts[idx + 1 : hi + 1] - ts[idx:hi]
        gaps = np.flatnonzero(diffs != FIVE_MINUTE_MS)
        if len(gaps):
            hi = idx + int(gaps[0])
    return lo, hi


def process_symbol(args: tuple[str, list[Path], np.ndarray, np.ndarray]) -> dict[str, Any]:
    sym, files, btc_close_ms, btc_bear = args
    arr = load_5m_full(files)
    if arr is None:
        return {"symbol": sym, "rows": []}
    ts, o, h, l, c, v, tick, dec = arr
    bars_4h = aggregate_complete_4h(ts, o, h, l, c)
    if len(bars_4h) < 30:
        return {"symbol": sym, "rows": []}

    asof_ms = int(ts[-1]) + FIVE_MINUTE_MS
    lines = _lines_by_contiguous_4h_segment(bars_4h, asof_ms)
    if not lines:
        return {"symbol": sym, "rows": []}

    atr5 = compute_atr14_series(h, l, c)
    rng = np.random.default_rng(BASE_SEED ^ (abs(hash(sym)) % (2**31)))

    # First collect all valid first-contact 5m_wick_reclaim indices on this symbol
    signal_records: list[dict[str, Any]] = []
    touched_set: set[int] = set()

    for line in lines:
        if line.a.time >= line.b.time:
            continue
        limit_ms = line.touch_until_ms if line.touch_until_ms is not None else line.retired_ms
        if limit_ms is None:
            limit_ms = asof_ms
        boundary_ms = line.known_ms - FIVE_MINUTE_MS
        i0 = int(np.searchsorted(ts, boundary_ms))
        if i0 >= len(ts) or int(ts[i0]) != boundary_ms:
            continue
        end_idx = int(np.searchsorted(ts, limit_ms - FIVE_MINUTE_MS, side="right"))
        if end_idx <= i0 + 1:
            continue

        seg_ts = ts[i0:end_idx]
        gaps = np.flatnonzero((seg_ts[1:] - seg_ts[:-1]) != FIVE_MINUTE_MS)
        seg_len = int(gaps[0]) + 1 if len(gaps) else len(seg_ts)
        if seg_len < 2:
            continue
        seg_ts = seg_ts[:seg_len]
        seg_h = h[i0 : i0 + seg_len]
        seg_c = c[i0 : i0 + seg_len]

        slope = (line.b.price - line.a.price) / float(line.b.time - line.a.time)
        levels = line.b.price + slope * (seg_ts.astype(np.float64) - float(line.b.time))

        prev_ok = (seg_c[:-1] <= levels[:-1]) & (seg_h[:-1] < levels[:-1])
        cur_up = seg_h[1:] > seg_h[:-1]
        cur_hit = seg_h[1:] >= levels[1:]
        any_mask = prev_ok & cur_up & cur_hit
        first_hits = np.flatnonzero(any_mask)
        if not len(first_hits):
            continue
        pos = int(first_hits[0]) + 1
        g_idx = i0 + pos
        touched_set.add(g_idx)

        # Keep ONLY 5m_wick_reclaim (close <= level)
        if not (seg_c[pos] <= levels[pos]):
            continue
        lo, hi = contiguous_window_bounds(ts, g_idx, PRE_BARS, POST_BARS)
        if hi - g_idx < MIN_FWD_BARS or g_idx - lo < 20:
            continue

        lvl = float(levels[pos])
        bo, bh, bl, bc, bv = float(o[g_idx]), float(h[g_idx]), float(l[g_idx]), float(c[g_idx]), float(v[g_idx])
        if lvl <= 0 or bc <= 0 or bh <= 0:
            continue
        t_cur = int(ts[g_idx])
        close_ms = t_cur + FIVE_MINUTE_MS
        split = "IS" if t_cur < IS_END_MS else "OOS"
        atr_val = float(atr5[g_idx]) if math.isfinite(float(atr5[g_idx])) else (bh - bl)

        # Causal pre-touch features
        low_1h = float(l[max(lo, g_idx - 12) : g_idx + 1].min())
        low_4h = float(l[max(lo, g_idx - 48) : g_idx + 1].min())
        vol_prev20 = float(v[max(lo, g_idx - 20) : g_idx].mean()) if g_idx > lo else 0.0
        vol_ratio = bv / vol_prev20 if vol_prev20 > 0 else 1.0

        # Causal BTC 4H cloud state at trigger close
        bi = int(np.searchsorted(btc_close_ms, close_ms, side="right")) - 1
        b_bear = int(btc_bear[bi]) if bi >= 0 else -1

        signal_records.append({
            "g_idx": g_idx,
            "lo": lo,
            "hi": hi,
            "kind": "signal",
            "group_id": f"{sym}_{t_cur}",
            "symbol": sym,
            "split": split,
            "year": int(pd.Timestamp(t_cur, unit="ms", tz="UTC").year),
            "ts": t_cur,
            "close_ms": close_ms,
            "tick": tick,
            "dec": dec,
            "level": lvl,
            "open": bo,
            "high": bh,
            "low": bl,
            "close": bc,
            "atr5m": atr_val,
            "atr5m_pct": atr_val / bc * 100.0,
            "pierce_pct": (bh - lvl) / lvl * 100.0,
            "reclaim_pct": (bh - bc) / bh * 100.0,
            "risk_pct_from_close": (bh - bc) / bc * 100.0,
            "upper_wick_ratio": (bh - max(bo, bc)) / max(1e-12, bh - bl),
            "body_pct": (bc - bo) / bo * 100.0,
            "low_1h": low_1h,
            "low_4h": low_4h,
            "runup_1h_pct": (bh / low_1h - 1.0) * 100.0 if low_1h > 0 else 0.0,
            "runup_4h_pct": (bh / low_4h - 1.0) * 100.0 if low_4h > 0 else 0.0,
            "vol_ratio_5m": vol_ratio,
            "line_age_4h": (t_cur - line.b.time) / float(FOUR_HOUR_MS),
            "btc_4h_bear": b_bear,
        })

    if not signal_records:
        return {"symbol": sym, "rows": []}

    # Add 1:2 matched random short controls within +-14d (same symbol, same split, non-touched bar)
    all_records: list[dict[str, Any]] = []
    windows_to_save: dict[str, np.ndarray] = {}

    for rec in signal_records:
        gid = rec["group_id"]
        sig_id = f"sig_{gid}"
        g_idx, lo, hi = rec["g_idx"], rec["lo"], rec["hi"]
        rec_out = {k: val for k, val in rec.items() if k not in ("g_idx", "lo", "hi")}
        rec_out["event_id"] = sig_id
        rec_out["win_idx"] = g_idx - lo
        rec_out["win_len"] = hi - lo + 1
        all_records.append(rec_out)
        windows_to_save[sig_id] = np.column_stack([
            ts[lo : hi + 1].astype(np.float64),
            o[lo : hi + 1],
            h[lo : hi + 1],
            l[lo : hi + 1],
            c[lo : hi + 1],
        ])

        # Draw 2 matched controls (same split!)
        win_lo = max(PRE_BARS, g_idx - CTRL_RADIUS)
        win_hi = min(len(ts) - MIN_FWD_BARS - 1, g_idx + CTRL_RADIUS)
        if win_hi <= win_lo + 10:
            continue
        drawn = 0
        for attempt in range(40):
            if drawn >= CTRL_DRAWS:
                break
            ci = int(rng.integers(win_lo, win_hi))
            if abs(ci - g_idx) < CTRL_MIN_GAP or ci in touched_set:
                continue
            ct = int(ts[ci])
            c_split = "IS" if ct < IS_END_MS else "OOS"
            if c_split != rec["split"]:
                continue
            clo, chi = contiguous_window_bounds(ts, ci, PRE_BARS, POST_BARS)
            if chi - ci < MIN_FWD_BARS or ci - clo < 20:
                continue
            drawn += 1
            cid = f"ctl{drawn}_{gid}"
            c_o, c_h, c_l, c_c = float(o[ci]), float(h[ci]), float(l[ci]), float(c[ci])
            c_atr = float(atr5[ci]) if math.isfinite(float(atr5[ci])) else (c_h - c_l)
            c_l1 = float(l[max(clo, ci - 12) : ci + 1].min())
            c_l4 = float(l[max(clo, ci - 48) : ci + 1].min())
            c_close_ms = ct + FIVE_MINUTE_MS
            bi = int(np.searchsorted(btc_close_ms, c_close_ms, side="right")) - 1
            b_bear = int(btc_bear[bi]) if bi >= 0 else -1
            all_records.append({
                "event_id": cid,
                "kind": "control",
                "group_id": gid,
                "symbol": sym,
                "split": c_split,
                "year": int(pd.Timestamp(ct, unit="ms", tz="UTC").year),
                "ts": ct,
                "close_ms": c_close_ms,
                "tick": tick,
                "dec": dec,
                "level": float("nan"),
                "open": c_o,
                "high": c_h,
                "low": c_l,
                "close": c_c,
                "atr5m": c_atr,
                "atr5m_pct": c_atr / c_c * 100.0,
                "pierce_pct": float("nan"),
                "reclaim_pct": (c_h - c_c) / c_h * 100.0,
                "risk_pct_from_close": (c_h - c_c) / c_c * 100.0,
                "upper_wick_ratio": (c_h - max(c_o, c_c)) / max(1e-12, c_h - c_l),
                "body_pct": (c_c - c_o) / c_o * 100.0,
                "low_1h": c_l1,
                "low_4h": c_l4,
                "runup_1h_pct": (c_h / c_l1 - 1.0) * 100.0 if c_l1 > 0 else 0.0,
                "runup_4h_pct": (c_h / c_l4 - 1.0) * 100.0 if c_l4 > 0 else 0.0,
                "vol_ratio_5m": 1.0,
                "line_age_4h": float("nan"),
                "btc_4h_bear": b_bear,
                "win_idx": ci - clo,
                "win_len": chi - clo + 1,
            })
            windows_to_save[cid] = np.column_stack([
                ts[clo : chi + 1].astype(np.float64),
                o[clo : chi + 1],
                h[clo : chi + 1],
                l[clo : chi + 1],
                c[clo : chi + 1],
            ])

    np.savez_compressed(CACHE_DIR / f"{sym}.npz", **windows_to_save)
    return {"symbol": sym, "rows": all_records}


def main() -> None:
    t0 = time.time()
    sym_files = discover_symbols()
    btc_close_ms, btc_bear = compute_btc_4h_cloud(sym_files)
    print(f"BTC 4H cloud ready: {len(btc_close_ms)} bars (bear share {btc_bear.mean()*100:.1f}%)")

    items = [(sym, files, btc_close_ms, btc_bear) for sym, files in sorted(sym_files.items())]
    all_rows: list[dict[str, Any]] = []
    workers = min(8, os.cpu_count() or 4)
    with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
        for i, res in enumerate(ex.map(process_symbol, items, chunksize=4), 1):
            if res["rows"]:
                all_rows.extend(res["rows"])
            if i % 100 == 0 or i == len(items):
                print(f"  cached {i}/{len(items)} symbols ({time.time()-t0:.1f}s), rows={len(all_rows)}", flush=True)

    df = pd.DataFrame(all_rows)
    df.to_csv(HERE / "events_catalog.csv", index=False)
    sig = df[df["kind"] == "signal"]
    ctl = df[df["kind"] == "control"]
    summary = {
        "elapsed_sec": round(time.time() - t0, 2),
        "symbols_with_events": int(sig["symbol"].nunique()),
        "total_signals": int(len(sig)),
        "is_signals": int((sig["split"] == "IS").sum()),
        "oos_signals": int((sig["split"] == "OOS").sum()),
        "total_controls": int(len(ctl)),
        "is_controls": int((ctl["split"] == "IS").sum()),
        "oos_controls": int((ctl["split"] == "OOS").sum()),
        "is_years": sig[sig["split"] == "IS"]["year"].value_counts().sort_index().to_dict(),
        "oos_years": sig[sig["split"] == "OOS"]["year"].value_counts().sort_index().to_dict(),
    }
    (HERE / "dataset_summary.json").write_text(json.dumps(summary, indent=2))
    print("DATASET BUILT:", json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

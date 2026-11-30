"""Run the 9-year (2018-2026 BTC/ETH) and multi-year (52 core alts) V1.9 4H trendline scenario matrix in NautilusTrader 1.231.0.

Run with: /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-trendline4h-reclaim-matrix-20261123-v1/run_backtest.py
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from decimal import Decimal
import json
import math
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native  # noqa: E402
from yoyo.monitor import trendline_break_rules as rules  # noqa: E402

CFG = json.loads((HERE / "config.json").read_text())
CACHE_DIR = HERE / "cache_full"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

H1_MS = 3_600_000
H4_MS = 4 * 3_600_000
CUTOFF_MS = 1794225600000  # 2026-11-09 12:00 UTC

MAKER_FEE = float(CFG["costs"]["maker_fee"])
TAKER_FEE = float(CFG["costs"]["taker_fee"])

STATIC_POLICY = ExitPolicy(
    trail_arm_r=float("inf"),
    opposite_hour_exit=False,
    round_trip_cost=0.0,
    target_from_entry=True,
    intrabar_path="OHLC",
    monotone_segments=True,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)

STRUCT_POLICY = ExitPolicy(
    opposite_hour_exit=True,
    hour_exit_from_entry=True,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)


def fetch_or_load_okx_spot_2018_2019(base: str, bar: str) -> pd.DataFrame:
    cache_file = CACHE_DIR / f"okx_spot_{base}_{bar}_2018_2019.csv"
    if cache_file.exists():
        df = pd.read_csv(cache_file)
        df["ts"] = df["ts"].astype(np.int64)
        for c in ("open", "high", "low", "close"):
            df[c] = df[c].astype(float)
        return df

    from yoyo.monitor.okx import OKX
    client = OKX(priority="background")
    inst = f"{base}-USDT"
    step = H4_MS if bar == "4H" else H1_MS
    after = 1577836800000 + step  # 2020-01-01 00:00 UTC + 1 bar
    rows_all: dict[int, tuple[int, float, float, float, float]] = {}
    max_pages = 25 if bar == "4H" else 80
    for _ in range(max_pages):
        raw = client.get("/api/v5/market/history-candles", {"instId": inst, "bar": bar, "after": str(after), "limit": "300"})
        if not raw:
            break
        for r in raw:
            if str(r[8]) == "1":
                ts = int(r[0])
                rows_all[ts] = (ts, float(r[1]), float(r[2]), float(r[3]), float(r[4]))
        oldest = min(int(r[0]) for r in raw)
        if oldest >= after:
            break
        after = oldest
    df = pd.DataFrame(sorted(rows_all.values()), columns=["ts", "open", "high", "low", "close"])
    df.to_csv(cache_file, index=False)
    return df


def load_bn_15m_to_1h_4h(base: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    c1 = CACHE_DIR / f"bn_{base}_1H_2020_2026.csv"
    c4 = CACHE_DIR / f"bn_{base}_4H_2020_2026.csv"
    if c1.exists() and c4.exists():
        return pd.read_csv(c1), pd.read_csv(c4)

    p15 = ROOT / "data/crypto/market/kline_preholdout_binance_um15m/downloads" / f"{base}USDT"
    zips = sorted(p15.glob("*.zip"))
    dfs = []
    for z in zips:
        with zipfile.ZipFile(z) as zf:
            name = zf.namelist()[0]
            with zf.open(name) as f:
                fb = f.read(1)
                f.seek(0)
                if fb.isdigit():
                    df = pd.read_csv(f, header=None, usecols=[0, 1, 2, 3, 4], names=["ts", "open", "high", "low", "close"])
                else:
                    df = pd.read_csv(f, usecols=[0, 1, 2, 3, 4], names=["ts", "open", "high", "low", "close"], header=0)
                dfs.append(df)
    full = pd.concat(dfs, ignore_index=True)
    full["ts"] = full["ts"].astype(np.int64)
    for col in ("open", "high", "low", "close"):
        full[col] = full[col].astype(float)
    full = full.sort_values("ts").drop_duplicates("ts")
    full["ts1"] = (full["ts"] // H1_MS) * H1_MS
    full["ts4"] = (full["ts"] // H4_MS) * H4_MS

    g1 = full.groupby("ts1", as_index=False).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), cnt=("ts", "count"))
    g1 = g1[g1["cnt"] == 4].rename(columns={"ts1": "ts"})[["ts", "open", "high", "low", "close"]]

    g4 = full.groupby("ts4", as_index=False).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), cnt=("ts", "count"))
    g4 = g4[g4["cnt"] == 16].rename(columns={"ts4": "ts"})[["ts", "open", "high", "low", "close"]]
    g1.to_csv(c1, index=False)
    g4.to_csv(c4, index=False)
    return g1, g4


def load_leader_9yr(base: str) -> tuple[pd.DataFrame, pd.DataFrame, float, int]:
    """Return 2018-01 to 2026-11 contiguous 1H and 4H DataFrames for BTC or ETH."""
    s1 = fetch_or_load_okx_spot_2018_2019(base, "1H")
    s4 = fetch_or_load_okx_spot_2018_2019(base, "4H")
    b1, b4 = load_bn_15m_to_1h_4h(base)

    h4_file = sorted((ROOT / "data/crypto/market/okx_swap_4h_20261109").glob(f"okx_{base}_USDT_SWAP_4H_*.csv"))[-1]
    o4 = pd.read_csv(h4_file)[["ts", "open", "high", "low", "close"]]

    h1_frames = []
    for d in (
        ROOT / "data/crypto/market/okx_swap_1h_windows_20261109",
        ROOT / "experiments/active/exp-trendline4h-v19-touch-short-20261117-v1/cache_1h",
    ):
        p = d / f"okx_{base}_USDT_SWAP_1H.csv"
        if p.exists():
            h1_frames.append(pd.read_csv(p)[["ts", "open", "high", "low", "close"]])
    o1 = pd.concat(h1_frames, ignore_index=True)

    m4 = pd.concat([o4, b4, s4], ignore_index=True)
    m4["ts"] = m4["ts"].astype(np.int64)
    m4 = m4[m4["ts"] + H4_MS <= CUTOFF_MS].drop_duplicates("ts", keep="first").sort_values("ts").reset_index(drop=True)

    m1 = pd.concat([o1, b1, s1], ignore_index=True)
    m1["ts"] = m1["ts"].astype(np.int64)
    m1 = m1[m1["ts"] + H1_MS <= CUTOFF_MS].drop_duplicates("ts", keep="first").sort_values("ts").reset_index(drop=True)

    dec = 1 if base == "BTC" else 2
    tick = 0.1 if base == "BTC" else 0.01
    for col in ("open", "high", "low", "close"):
        m4[col] = np.round(m4[col].astype(float) / tick) * tick
        m1[col] = np.round(m1[col].astype(float) / tick) * tick
    return m1, m4, tick, dec


def load_alt_multiyear(kf: Path) -> tuple[str, pd.DataFrame, pd.DataFrame, float, int]:
    base = kf.name.split("_")[1]
    df15 = pd.read_csv(kf, usecols=["ts", "open", "high", "low", "close"])
    df15["ts"] = df15["ts"].astype(np.int64)
    for col in ("open", "high", "low", "close"):
        df15[col] = df15[col].astype(float)
    df15 = df15.sort_values("ts").drop_duplicates("ts")
    df15["ts1"] = (df15["ts"] // H1_MS) * H1_MS
    df15["ts4"] = (df15["ts"] // H4_MS) * H4_MS

    g1 = df15.groupby("ts1", as_index=False).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), cnt=("ts", "count"))
    g1 = g1[g1["cnt"] == 4].rename(columns={"ts1": "ts"})[["ts", "open", "high", "low", "close"]]

    g4 = df15.groupby("ts4", as_index=False).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), cnt=("ts", "count"))
    g4 = g4[g4["cnt"] == 16].rename(columns={"ts4": "ts"})[["ts", "open", "high", "low", "close"]]

    # Append 2024-2026 OKX 4H and 1H
    okx4_f = sorted((ROOT / "data/crypto/market/okx_swap_4h_20261109").glob(f"okx_{base}_USDT_SWAP_4H_*.csv"))
    if okx4_f:
        o4 = pd.read_csv(okx4_f[-1])[["ts", "open", "high", "low", "close"]]
        g4 = pd.concat([o4, g4], ignore_index=True)
    h1_frames = [g1]
    for d in (
        ROOT / "data/crypto/market/okx_swap_1h_windows_20261109",
        ROOT / "experiments/active/exp-trendline4h-v19-touch-short-20261117-v1/cache_1h",
    ):
        p = d / f"okx_{base}_USDT_SWAP_1H.csv"
        if p.exists():
            h1_frames.insert(0, pd.read_csv(p)[["ts", "open", "high", "low", "close"]])
    g1 = pd.concat(h1_frames, ignore_index=True)

    g4["ts"] = g4["ts"].astype(np.int64)
    g4 = g4[g4["ts"] + H4_MS <= CUTOFF_MS].drop_duplicates("ts", keep="first").sort_values("ts").reset_index(drop=True)
    g1["ts"] = g1["ts"].astype(np.int64)
    g1 = g1[g1["ts"] + H1_MS <= CUTOFF_MS].drop_duplicates("ts", keep="first").sort_values("ts").reset_index(drop=True)

    # Determine reasonable tick size (at most 6 decimals)
    min_px = float(g1["low"].min())
    dec = 6 if min_px < 0.01 else (5 if min_px < 0.1 else (4 if min_px < 10 else (3 if min_px < 100 else 2)))
    tick = float(Decimal(10) ** -dec)
    for col in ("open", "high", "low", "close"):
        g4[col] = np.round(g4[col].astype(float) / tick) * tick
        g1[col] = np.round(g1[col].astype(float) / tick) * tick
    return base, g1, g4, tick, dec


def align_tick(val: float, tick: float, dec: int, mode: str = "nearest") -> float:
    q = val / tick
    if mode == "floor":
        return round(math.floor(q + 1e-8) * tick, dec)
    if mode == "ceil":
        return round(math.ceil(q - 1e-8) * tick, dec)
    return round(round(q) * tick, dec)


def extract_symbol_scenarios(
    base: str,
    tier: str,
    m1: pd.DataFrame,
    m4: pd.DataFrame,
    tick: float,
    dec: int,
    btc_bull_by_4h_close: dict[int, bool],
) -> tuple[list[dict], dict[int, tuple[float, float, float]]]:
    """Extract causal signals across all scenarios on one symbol."""
    bars4 = [{"time": int(r.ts), "open": float(r.open), "high": float(r.high), "low": float(r.low), "close": float(r.close)} for r in m4.itertuples()]
    bars1 = [{"time": int(r.ts), "open": float(r.open), "high": float(r.high), "low": float(r.low), "close": float(r.close)} for r in m1.itertuples()]
    asof_ms = int(m4["ts"].max()) + H4_MS
    closed4 = rules._closed_bars(bars4, H4_MS, asof_ms)
    if len(closed4) < 80:
        return [], {}
    atr4 = rules._pine_atr(closed4)
    lines = rules._lines_by_contiguous_4h_segment(closed4, asof_ms)
    evs1 = rules.events(f"{base}-USDT-SWAP", bars4, bars1, asof_ms, include_touches=True)

    ts4 = np.array([b.time for b in closed4], dtype=np.int64)
    o4 = np.array([b.open for b in closed4], dtype=float)
    h4 = np.array([b.high for b in closed4], dtype=float)
    l4 = np.array([b.low for b in closed4], dtype=float)
    c4 = np.array([b.close for b in closed4], dtype=float)
    idx4 = {int(t): i for i, t in enumerate(ts4)}
    ema20_4h = pd.Series(c4).ewm(span=20, adjust=False).mean().to_numpy()
    ema50_4h = pd.Series(c4).ewm(span=50, adjust=False).mean().to_numpy()

    ts1 = m1["ts"].to_numpy(np.int64)
    o1 = m1["open"].to_numpy(float)
    h1 = m1["high"].to_numpy(float)
    l1 = m1["low"].to_numpy(float)
    c1 = m1["close"].to_numpy(float)
    idx1_by_close = {int(t + H1_MS): i for i, t in enumerate(ts1)}
    idx1_by_open = {int(t): i for i, t in enumerate(ts1)}
    ema20_1h = pd.Series(c1).ewm(span=20, adjust=False).mean().to_numpy()
    ema50_1h = pd.Series(c1).ewm(span=50, adjust=False).mean().to_numpy()

    signals: list[dict] = []

    def add_signal(scenario: str, side: int, confirm_close_ms: int, raw_stop: float, line: rules._Line, extra_meta: dict | None = None):
        j1 = idx1_by_close.get(int(confirm_close_ms))
        j1_next = idx1_by_open.get(int(confirm_close_ms))
        if j1 is None or j1_next is None or j1_next != j1 + 1:
            return
        entry_close = float(c1[j1])
        entry_open = float(o1[j1_next])
        # Cap stop risk between 0.4% and 6.5% so extreme outliers do not distort
        min_dist = max(2 * tick, 0.004 * entry_open)
        max_dist = 0.065 * entry_open
        if side == 1:
            dist = np.clip(max(entry_open, entry_close) - raw_stop, min_dist, max_dist)
            stop = align_tick(min(entry_open, entry_close) - dist, tick, dec, "floor")
            risk = entry_open - stop
        else:
            dist = np.clip(raw_stop - min(entry_open, entry_close), min_dist, max_dist)
            stop = align_tick(max(entry_open, entry_close) + dist, tick, dec, "ceil")
            risk = stop - entry_open
        if risk < 2 * tick:
            return
        row = {
            "scenario": scenario,
            "tier": tier,
            "symbol": f"{base}-USDT-SWAP",
            "raw_sym": base,
            "side": side,
            "j1": j1,
            "entry_j1": j1_next,
            "confirm_close_ms": int(confirm_close_ms),
            "entry_close": entry_close,
            "entry_open": entry_open,
            "stop": stop,
            "risk": risk,
            "tick": tick,
            "dec": dec,
            "a_ms": int(line.a.time),
            "a_price": float(line.a.price),
            "b_ms": int(line.b.time),
            "b_price": float(line.b.price),
        }
        if extra_meta:
            row.update(extra_meta)
        signals.append(row)

    # Walk all V1.9 4H lines
    for ln in lines:
        i_known = idx4.get(ln.known_ms)
        if i_known is None:
            continue
        i_ret = idx4.get(ln.retired_ms, len(closed4) - 1)
        ret_bar = i_ret - 1
        lv_ret = ln.level_at_time(ts4[ret_bar])
        is_4h_break = (ln.touch_until_ms is None) and (i_ret < len(closed4) - 1) and (c4[ret_bar] > lv_ret + 0.15 * atr4[ret_bar])

        # --- Scenario L1 & L2: 4H Confirmed Break Long ---
        if is_4h_break:
            confirm_ms = int(ln.retired_ms)
            b_px = float(c4[ret_bar])
            dist_above_pct = (b_px / lv_ret - 1.0) * 100.0
            own_bull = bool(ema20_4h[ret_bar] > ema50_4h[ret_bar])
            btc_bull = bool(btc_bull_by_4h_close.get(confirm_ms, own_bull))
            raw_stop_long = min(lv_ret - 0.30 * atr4[ret_bar], b_px - 1.0 * atr4[ret_bar])

            add_signal("L1_4h_break_all_long", 1, confirm_ms, raw_stop_long, ln, {"btc_bull": btc_bull, "own_bull": own_bull})
            if own_bull and btc_bull and dist_above_pct <= 3.5:
                add_signal("L2_4h_break_bull_tight_long", 1, confirm_ms, raw_stop_long, ln, {"btc_bull": btc_bull, "own_bull": own_bull})

            # --- Scenario S1: 4H Confirmed Break -> Reclaim Below Line Short within 30 4H bars (5 days) ---
            peak_hi = float(max(h4[max(i_known, ret_bar - 1): ret_bar + 1]))
            for j in range(i_ret, min(len(c4) - 1, i_ret + 30)):
                peak_hi = max(peak_hi, float(h4[j]))
                lv_j = ln.level_at_time(ts4[j])
                if (peak_hi / lv_j - 1.0) > 0.065:
                    # Ran > +6.5% above line -> genuine breakout, cancel S1 watch
                    break
                if c4[j] < lv_j:
                    rec_close_ms = int(ts4[j] + H4_MS)
                    raw_stop_s1 = max(peak_hi, float(c4[j] + 0.5 * atr4[j]))
                    add_signal("S1_4h_break_reclaim_short", -1, rec_close_ms, raw_stop_s1, ln)
                    break

        # --- Scenario S2: First 4H touch/pierce -> 4H closes below line & prior 4H low within 18 4H bars (72h) ---
        ft_i = None
        for i in range(i_known, min(len(c4) - 1, i_known + 180)):
            if h4[i] >= ln.level_at_time(ts4[i]):
                ft_i = i
                break
        if ft_i is not None:
            peak_hi = float(h4[ft_i])
            for j in range(ft_i, min(len(c4) - 1, ft_i + 18)):
                peak_hi = max(peak_hi, float(h4[j]))
                lv_j = ln.level_at_time(ts4[j])
                if (peak_hi / lv_j - 1.0) > 0.045:
                    break
                if j > ft_i and c4[j] < lv_j and c4[j] < l4[j - 1]:
                    s2_close_ms = int(ts4[j] + H4_MS)
                    raw_stop_s2 = max(peak_hi, float(c4[j] + 0.5 * atr4[j]))
                    add_signal("S2_pierce_breakdown_short", -1, s2_close_ms, raw_stop_s2, ln)
                    break

        # --- Scenario S3: First 4H touch -> next 1..3 4H bars break below touch-bar low without exceeding touch high ---
        touch4_i = None
        for i in range(i_known, min(len(c4) - 1, i_ret)):
            lv_i = ln.level_at_time(ts4[i])
            if h4[i] >= lv_i and c4[i] <= lv_i:
                touch4_i = i
                break
        if touch4_i is not None:
            t_hi = float(h4[touch4_i])
            t_lo = float(l4[touch4_i])
            for j in range(touch4_i + 1, min(len(c4) - 1, touch4_i + 4)):
                if h4[j] > t_hi:
                    break
                if c4[j] < t_lo and c4[j] < ln.level_at_time(ts4[j]):
                    s3_close_ms = int(ts4[j] + H4_MS)
                    raw_stop_s3 = max(t_hi, float(c4[j] + 0.5 * atr4[j]))
                    add_signal("S3_touch_next4h_breaklow_short", -1, s3_close_ms, raw_stop_s3, ln)
                    break

    # --- Scenario L3: 1H First Break + 1H Cloud Bull + BTC 4H Cloud Bull ---
    lines_by_ab = {(int(ln.a.time), int(ln.b.time)): ln for ln in lines}
    for e in evs1:
        if e["kind"] != "break" or e.get("prebreak_low") is None:
            continue
        c_ms = int(e["confirmed_ms"])
        j1 = idx1_by_close.get(c_ms)
        if j1 is None:
            continue
        own1_bull = bool(ema20_1h[j1] > ema50_1h[j1])
        h4_boundary = (c_ms // H4_MS) * H4_MS
        btc_bull = bool(btc_bull_by_4h_close.get(h4_boundary, True))
        if own1_bull and btc_bull:
            ln = lines_by_ab.get((int(e["a_ms"]), int(e["b_ms"])))
            if ln is not None:
                add_signal("L3_1h_break_btc_bull_long", 1, c_ms, float(e["prebreak_low"]), ln)

    return signals, {}


def main() -> int:
    t0 = time.time()
    rng = np.random.default_rng(int(CFG["control"]["seed"]))

    print("1. Loading 9-year (2018-2026) 1H & 4H series for BTC and ETH...", flush=True)
    btc_1h, btc_4h, btc_tick, btc_dec = load_leader_9yr("BTC")
    eth_1h, eth_4h, eth_tick, eth_dec = load_leader_9yr("ETH")

    btc_c4 = btc_4h["close"].to_numpy(float)
    btc_e20 = pd.Series(btc_c4).ewm(span=20, adjust=False).mean().to_numpy()
    btc_e50 = pd.Series(btc_c4).ewm(span=50, adjust=False).mean().to_numpy()
    btc_bull_by_4h_close = {
        int(ts + H4_MS): bool(b20 > b50)
        for ts, b20, b50 in zip(btc_4h["ts"].to_numpy(np.int64), btc_e20, btc_e50)
    }

    symbol_data: dict[str, tuple[pd.DataFrame, pd.DataFrame, float, int, str]] = {
        "BTC": (btc_1h, btc_4h, btc_tick, btc_dec, "BTC_9yr"),
        "ETH": (eth_1h, eth_4h, eth_tick, eth_dec, "ETH_9yr"),
    }

    kd_files = sorted((ROOT / "data/crypto/market/kline_deep").glob("okx_*_USDT_SWAP_15m_*.csv"))
    print(f"2. Loading {len(kd_files)-2} core altcoins multi-year 1H & 4H series from local SSD...", flush=True)
    for kf in kd_files:
        base = kf.name.split("_")[1]
        if base in ("BTC", "ETH"):
            continue
        base, g1, g4, tick, dec = load_alt_multiyear(kf)
        symbol_data[base] = (g1, g4, tick, dec, "ALTS_core52")

    all_signals: list[dict] = []
    for base, (m1, m4, tick, dec, tier) in symbol_data.items():
        sigs, _ = extract_symbol_scenarios(base, tier, m1, m4, tick, dec, btc_bull_by_4h_close)
        all_signals.extend(sigs)

    # Build Scenario S4: BTC + ETH Dual-Leader Sync Short (when both BTC and ETH trigger S1 or S2 within 48 hours of each other)
    btc_short_times = sorted({
        s["confirm_close_ms"] for s in all_signals
        if s["raw_sym"] == "BTC" and s["scenario"] in ("S1_4h_break_reclaim_short", "S2_pierce_breakdown_short")
    })
    eth_short_times = sorted({
        s["confirm_close_ms"] for s in all_signals
        if s["raw_sym"] == "ETH" and s["scenario"] in ("S1_4h_break_reclaim_short", "S2_pierce_breakdown_short")
    })
    seen_s4 = set()
    for s in list(all_signals):
        if s["raw_sym"] == "ETH" and s["scenario"] in ("S1_4h_break_reclaim_short", "S2_pierce_breakdown_short"):
            t_eth = s["confirm_close_ms"]
            if any(abs(t_eth - t_btc) <= 48 * H1_MS for t_btc in btc_short_times):
                key = ("ETH", t_eth)
                if key not in seen_s4:
                    seen_s4.add(key)
                    s4 = dict(s, scenario="S4_dual_leader_sync_short")
                    all_signals.append(s4)
        elif s["raw_sym"] == "BTC" and s["scenario"] in ("S1_4h_break_reclaim_short", "S2_pierce_breakdown_short"):
            t_btc = s["confirm_close_ms"]
            if any(abs(t_btc - t_eth) <= 48 * H1_MS for t_eth in eth_short_times):
                key = ("BTC", t_btc)
                if key not in seen_s4:
                    seen_s4.add(key)
                    s4 = dict(s, scenario="S4_dual_leader_sync_short")
                    all_signals.append(s4)

    print(f"3. Extracted {len(all_signals)} causal signals across 7 scenarios. Building 1:2 matched controls...", flush=True)

    # Add contiguous block info to each symbol's 1H DataFrame and draw 1:2 matched controls
    trades_rows: list[dict] = []
    sym_1h_prepared: dict[str, tuple[pd.DataFrame, float, int]] = {}
    for base, (m1, m4, tick, dec, tier) in symbol_data.items():
        df = m1.copy()
        df["close_ms"] = df["ts"] + H1_MS
        ts = df["ts"].to_numpy(np.int64)
        brk = np.flatnonzero(np.diff(ts) != H1_MS) + 1
        block = np.zeros(len(df), np.int64)
        block[brk] = 1
        df["block"] = np.cumsum(block)
        sym_1h_prepared[base] = (df, tick, dec)

    sig_df = pd.DataFrame(all_signals)
    for (base, scenario), g in sig_df.groupby(["raw_sym", "scenario"]):
        df, tick, dec = sym_1h_prepared[str(base)]
        n = len(df)
        open_ = df["open"].to_numpy(float)
        close_ = df["close"].to_numpy(float)
        block = df["block"].to_numpy(np.int64)
        ts_arr = df["ts"].to_numpy(np.int64)
        close_ms_arr = df["close_ms"].to_numpy(np.int64)

        taken = np.zeros(n, dtype=bool)
        for r in g.itertuples(index=False):
            taken[max(0, int(r.j1) - 12): min(n, int(r.j1) + 13)] = True

        all_idx = np.arange(n)
        has_forward = np.zeros(n, dtype=bool)
        if n > 1:
            has_forward[:-1] = (block[:-1] == block[1:])

        for r in g.itertuples(index=False):
            srow = r._asdict()
            srow["kind"] = "signal"
            srow["group"] = f"{r.symbol}:{r.scenario}:{r.confirm_close_ms}"
            trades_rows.append(srow)

            j1 = int(r.j1)
            side = int(r.side)
            rel_risk = float(r.risk) / float(r.entry_open)
            cand = np.flatnonzero(
                has_forward
                & (~taken)
                & (block == block[j1])
                & (np.abs(all_idx - j1) <= 720)
            )
            draws = min(2, len(cand))
            if draws > 0:
                chosen = rng.choice(cand, size=draws, replace=False)
                for b in chosen:
                    b = int(b)
                    taken[max(0, b - 6): min(n, b + 7)] = True
                    eb = b + 1
                    e_open = float(open_[eb])
                    e_close = float(close_[b])
                    dist = max(2 * tick, rel_risk * e_open)
                    if side == 1:
                        c_stop = align_tick(min(e_open, e_close) - dist, tick, dec, "floor")
                        c_risk = e_open - c_stop
                    else:
                        c_stop = align_tick(max(e_open, e_close) + dist, tick, dec, "ceil")
                        c_risk = c_stop - e_open
                    if c_risk < 2 * tick:
                        continue
                    crow = dict(srow)
                    crow.update({
                        "kind": "control",
                        "j1": b,
                        "entry_j1": eb,
                        "confirm_close_ms": int(close_ms_arr[b]),
                        "entry_close": e_close,
                        "entry_open": e_open,
                        "stop": c_stop,
                        "risk": c_risk,
                    })
                    trades_rows.append(crow)

    trades = pd.DataFrame(trades_rows).sort_values(["raw_sym", "confirm_close_ms", "scenario", "kind"]).reset_index(drop=True)
    trades.insert(0, "trade_id", [f"m{r.kind[0]}{i:06d}" for i, r in enumerate(trades.itertuples(index=False))])
    trades.to_csv(HERE / "trades.csv", index=False)
    print(f"4. Total trades (signals + controls): {len(trades)}. Running NautilusTrader 1.231.0 across 4 exit arms...", flush=True)

    # Execute 3 static R arms (tp_2r, tp_3r, tp_5r) via market_open and 1 dynamic structural exit arm (struct_exit) via hourly_close_mode
    all_out: list[pd.DataFrame] = []

    for arm_name, r_mult, max_hold_h in [
        ("tp_2r", 2.0, 168),
        ("tp_3r", 3.0, 168),
        ("tp_5r", 5.0, 336),
    ]:
        t_arm = time.time()
        arm_rows: list[pd.DataFrame] = []
        for base, g in trades.groupby("raw_sym", sort=True):
            df, tick, dec = sym_1h_prepared[str(base)]
            entries_meta = []
            for r in g.itertuples(index=False):
                i = int(r.entry_j1)
                side = int(r.side)
                raw_target = r.entry_open + side * r_mult * r.risk
                if raw_target <= 2 * tick:
                    continue
                tp = align_tick(raw_target, tick, dec, "ceil" if side == 1 else "floor")
                if side * (tp - r.entry_open) < tick * (1.0 - 1e-7):
                    continue
                if side * (r.entry_open - r.stop) < tick * (1.0 - 1e-7):
                    continue
                entries_meta.append({
                    "trade_id": r.trade_id,
                    "i": i,
                    "side": side,
                    "block": int(df["block"].iat[i]),
                    "entry": float(r.entry_open),
                    "stop": float(r.stop),
                    "risk": float(r.risk),
                    "target_price": tp,
                })
            if not entries_meta:
                continue
            eg_df = pd.DataFrame(entries_meta)
            for b, bg in eg_df.groupby("block"):
                idx = np.flatnonzero(df["block"].to_numpy() == b)
                lo = max(int(idx[0]), int(bg["i"].min()))
                hi = int(idx[-1])
                frame = df.iloc[lo: hi + 1].copy()
                frame = frame.set_index(pd.to_datetime(frame["close_ms"], unit="ms", utc=True))[["open", "high", "low", "close"]]
                end_indices = np.minimum(hi - lo, (bg["i"].to_numpy() - lo) + max_hold_h)
                e = pd.DataFrame({
                    "trade_id": bg["trade_id"].to_numpy(),
                    "entry_i": bg["i"].to_numpy() - lo,
                    "side": bg["side"].to_numpy(),
                    "entry": bg["entry"].to_numpy(),
                    "stop": bg["stop"].to_numpy(),
                    "risk": bg["risk"].to_numpy(),
                    "target_price": bg["target_price"].to_numpy(),
                    "end_i": end_indices,
                })
                res_rows, _, _ = run_native(
                    frame,
                    np.full(len(frame), np.nan),
                    np.zeros(len(frame)),
                    e,
                    STATIC_POLICY,
                    tick=tick,
                    symbol="TKN",
                    execution_minutes=60,
                    entry_order_mode="market_open",
                )
                res_rows["hold_h"] = res_rows["exit_i"] - res_rows["entry_i"] + 1
                arm_rows.append(res_rows)
        arm_df = pd.concat(arm_rows, ignore_index=True)
        arm_df["exit_arm"] = arm_name
        all_out.append(arm_df)
        print(f"   Finished {arm_name} ({len(arm_df)} executions) in {time.time()-t_arm:.2f}s", flush=True)

    # Dynamic cloud exit arms: 1H cloud flip (h1_cloud_exit) & 4H cloud flip on 4H closes (h4_cloud_exit)
    for cloud_arm, max_hold_h in [("h1_cloud_exit", 240), ("h4_cloud_exit", 504)]:
        t_arm = time.time()
        struct_rows: list[pd.DataFrame] = []
        for base, g in trades.groupby("raw_sym", sort=True):
            df, tick, dec = sym_1h_prepared[str(base)]
            if cloud_arm == "h1_cloud_exit":
                c1 = df["close"].to_numpy(float)
                e20 = pd.Series(c1).ewm(span=20, adjust=False).mean().to_numpy()
                e50 = pd.Series(c1).ewm(span=50, adjust=False).mean().to_numpy()
                cloud_side = np.where(e20 > e50, 1.0, -1.0)
            else:
                # 4H cloud flip evaluated strictly at completed 4H closes (0 on intermediate 1H bars)
                m4 = symbol_data[str(base)][1]
                c4 = m4["close"].to_numpy(float)
                e20_4 = pd.Series(c4).ewm(span=20, adjust=False).mean().to_numpy()
                e50_4 = pd.Series(c4).ewm(span=50, adjust=False).mean().to_numpy()
                side_by_4h_close = {
                    int(ts + H4_MS): (1.0 if a > b else -1.0)
                    for ts, a, b in zip(m4["ts"].to_numpy(np.int64), e20_4, e50_4)
                }
                cloud_side = np.array([side_by_4h_close.get(int(cm), 0.0) for cm in df["close_ms"].to_numpy(np.int64)], dtype=float)

            entries_meta = []
            for r in g.itertuples(index=False):
                i = int(r.j1)
                side = int(r.side)
                entry_px = float(r.entry_close)
                dist = float(r.risk)
                stop_px = align_tick(entry_px - side * dist, tick, dec, "floor" if side == 1 else "ceil")
                if side * (entry_px - stop_px) < tick * (1.0 - 1e-7):
                    continue
                entries_meta.append({
                    "trade_id": r.trade_id,
                    "i": i,
                    "side": side,
                    "block": int(df["block"].iat[i]),
                    "entry": entry_px,
                    "stop": stop_px,
                    "risk": abs(entry_px - stop_px),
                })
            if not entries_meta:
                continue
            eg_df = pd.DataFrame(entries_meta)
            for b, bg in eg_df.groupby("block"):
                idx = np.flatnonzero(df["block"].to_numpy() == b)
                lo = max(int(idx[0]), int(bg["i"].min()))
                hi = int(idx[-1])
                frame = df.iloc[lo: hi + 1].copy()
                frame = frame.set_index(pd.to_datetime(frame["close_ms"], unit="ms", utc=True))[["open", "high", "low", "close"]]
                end_indices = np.minimum(hi - lo, (bg["i"].to_numpy() - lo) + max_hold_h)
                e = pd.DataFrame({
                    "trade_id": bg["trade_id"].to_numpy(),
                    "entry_i": bg["i"].to_numpy() - lo,
                    "side": bg["side"].to_numpy(),
                    "entry": bg["entry"].to_numpy(),
                    "stop": bg["stop"].to_numpy(),
                    "risk": bg["risk"].to_numpy(),
                    "end_i": end_indices,
                })
                res_rows, _, _ = run_native(
                    frame,
                    np.full(len(frame), np.nan),
                    cloud_side[lo: hi + 1],
                    e,
                    STRUCT_POLICY,
                    tick=tick,
                    symbol="TKN",
                    execution_minutes=60,
                    entry_order_mode="market",
                )
                res_rows["hold_h"] = res_rows["exit_i"] - res_rows["entry_i"]
                struct_rows.append(res_rows)
        struct_df = pd.concat(struct_rows, ignore_index=True)
        struct_df["exit_arm"] = cloud_arm
        all_out.append(struct_df)
        print(f"   Finished {cloud_arm} ({len(struct_df)} executions) in {time.time()-t_arm:.2f}s", flush=True)

    full_res = pd.concat(all_out, ignore_index=True)
    meta_cols = ["trade_id", "scenario", "tier", "kind", "symbol", "raw_sym", "group", "confirm_close_ms"]
    full_res = full_res.merge(trades[meta_cols], on="trade_id", how="left")
    full_res["year"] = pd.to_datetime(full_res["confirm_close_ms"], unit="ms").dt.year
    full_res.to_csv(HERE / "results.csv", index=False)

    # Summarize results by tier, scenario, exit_arm (Signal vs Control)
    summary_rows = []
    for (tier, scenario, exit_arm), g in full_res.groupby(["tier", "scenario", "exit_arm"]):
        sig = g[g["kind"] == "signal"]
        ctrl = g[g["kind"] == "control"]
        if sig.empty:
            continue
        c_mean_r = float(ctrl["net_r"].mean()) if not ctrl.empty else 0.0
        c_mean_bp = float(ctrl["net_notional_bp"].mean()) if not ctrl.empty else 0.0
        s_mean_r = float(sig["net_r"].mean())
        s_sum_r = float(sig["net_r"].sum())
        s_mean_bp = float(sig["net_notional_bp"].mean())
        s_sum_bp = float(sig["net_notional_bp"].sum())
        s_win = float((sig["net_r"] > 0).mean() * 100.0)
        summary_rows.append({
            "tier": tier,
            "scenario": scenario,
            "exit_arm": exit_arm,
            "n_sig": int(len(sig)),
            "win_pct": round(s_win, 1),
            "mean_net_r": round(s_mean_r, 3),
            "sum_net_r": round(s_sum_r, 2),
            "mean_net_bp": round(s_mean_bp, 1),
            "sum_net_pct": round(s_sum_bp / 100.0, 2),
            "ctrl_mean_r": round(c_mean_r, 3),
            "excess_r": round(s_mean_r - c_mean_r, 3),
            "excess_bp": round(s_mean_bp - c_mean_bp, 1),
        })
    sum_df = pd.DataFrame(summary_rows).sort_values(["tier", "scenario", "exit_arm"])
    sum_df.to_csv(HERE / "summary_table.csv", index=False)
    (HERE / "summary.json").write_text(json.dumps({
        "elapsed_sec": round(time.time() - t0, 2),
        "total_executions": int(len(full_res)),
        "rows": summary_rows,
    }, indent=2))
    print(f"\nCompleted all {len(full_res)} NautilusTrader executions in {time.time()-t0:.2f}s!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

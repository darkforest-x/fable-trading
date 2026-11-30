"""Build matched controls and run NautilusTrader 1.231.0 once for 1.5R / 2.0R / 3.0R touch-short arms.

Run with: /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-trendline4h-v19-touch-short-20261117-v1/run_backtest.py
"""
from __future__ import annotations

from decimal import Decimal
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native  # noqa: E402

CFG = json.loads((HERE / "config.json").read_text())
H1_BASE = ROOT / CFG["data"]["one_hour_base"]
H1_SUPP = ROOT / CFG["data"]["one_hour_supplement"]
CUTOFF_MS = int(CFG["data"]["cutoff_ms"])
H1_MS = 3_600_000
CTRL_RADIUS = 720
STOP_BARS = 11

POLICY = ExitPolicy(
    trail_arm_r=float("inf"),
    opposite_hour_exit=False,
    round_trip_cost=0.0,
    target_from_entry=True,
    intrabar_path=str(CFG["engine"]["intrabar_path"]),
    monotone_segments=bool(CFG["engine"]["monotone_segments"]),
    fill_maker_fee=float(CFG["costs"]["maker_fee"]),
    fill_taker_fee=float(CFG["costs"]["taker_fee"]),
)


def _decimal_places(val: str) -> int:
    exp = Decimal(val).as_tuple().exponent
    return max(0, -int(exp)) if isinstance(exp, int) else 0


def load_merged_1h(raw_sym: str) -> tuple[pd.DataFrame, float, int]:
    frames: list[pd.DataFrame] = []
    for root_dir in (H1_BASE, H1_SUPP):
        p = root_dir / f"okx_{raw_sym}_1H.csv"
        if p.exists():
            frames.append(pd.read_csv(p, dtype=str)[["ts", "open", "high", "low", "close"]])
    if not frames:
        return pd.DataFrame(), 0.0, 0
    raw = pd.concat(frames, ignore_index=True)
    raw["ts_int"] = raw["ts"].astype("int64")
    raw = raw[raw["ts_int"] + H1_MS <= CUTOFF_MS].copy()
    if raw["ts_int"].duplicated().any():
        dups = raw[raw["ts_int"].duplicated(keep=False)].copy()
        for c in ("open", "high", "low", "close"):
            dups[c + "_f"] = dups[c].astype(float)
        grp = dups.groupby("ts_int")[["open_f", "high_f", "low_f", "close_f"]].nunique()
        if (grp > 1).any().any():
            raise ValueError(f"Conflicting 1H candles detected for {raw_sym}")
        raw = raw.drop_duplicates(subset=["ts_int"], keep="first")
    raw = raw.sort_values("ts_int").reset_index(drop=True)

    dec = max(
        _decimal_places(v)
        for col in ("open", "high", "low", "close")
        for v in raw[col]
    )
    tick = float(Decimal(10) ** -dec)

    df = pd.DataFrame({
        "ts": raw["ts_int"].to_numpy(np.int64),
        "close_ms": raw["ts_int"].to_numpy(np.int64) + H1_MS,
        "open": raw["open"].astype(float).to_numpy(),
        "high": raw["high"].astype(float).to_numpy(),
        "low": raw["low"].astype(float).to_numpy(),
        "close": raw["close"].astype(float).to_numpy(),
    })
    ts = df["ts"].to_numpy(np.int64)
    brk = np.flatnonzero(np.diff(ts) != H1_MS) + 1
    block = np.zeros(len(df), np.int64)
    block[brk] = 1
    block = np.cumsum(block)
    block_start = np.zeros(len(df), np.int64)
    for b in np.unique(block):
        idx = np.flatnonzero(block == b)
        block_start[idx] = idx[0]
    df["block"] = block
    df["block_start"] = block_start
    return df, tick, dec


def build_trades(rng: np.random.Generator) -> tuple[pd.DataFrame, dict]:
    raw_touches = pd.read_csv(HERE / "raw_touch_events.csv")
    stats = {
        "raw_touches": int(len(raw_touches)),
        "excluded_no_bar": 0,
        "excluded_short_11h_window": 0,
        "excluded_no_forward_bar": 0,
        "excluded_open_beyond_stop": 0,
        "valid_signals": 0,
        "matched_controls": 0,
        "signals_with_lt2_controls": 0,
    }
    rows: list[dict] = []

    for raw_sym, g in raw_touches.groupby("raw_sym"):
        symbol = str(g["symbol"].iloc[0])
        df, tick, dec = load_merged_1h(str(raw_sym))
        if df.empty:
            stats["excluded_no_bar"] += len(g)
            continue

        pos_by_ts = {int(t): i for i, t in enumerate(df["ts"])}
        open_ = df["open"].to_numpy()
        high = df["high"].to_numpy()
        block = df["block"].to_numpy()
        bstart = df["block_start"].to_numpy()
        ts_arr = df["ts"].to_numpy(np.int64)
        close_ms = df["close_ms"].to_numpy(np.int64)
        n = len(df)

        # Precompute 11-bar rolling high within contiguous blocks
        high11 = np.full(n, np.nan)
        for j in range(n):
            if j - bstart[j] >= STOP_BARS - 1:
                high11[j] = high[j - STOP_BARS + 1: j + 1].max()

        valid_indices: list[int] = []
        sig_meta: list[tuple[int, dict]] = []
        for r in g.itertuples(index=False):
            j = pos_by_ts.get(int(r.candle_ms))
            if j is None:
                stats["excluded_no_bar"] += 1
                continue
            if j - bstart[j] < STOP_BARS - 1:
                stats["excluded_short_11h_window"] += 1
                continue
            if j + 1 >= n or block[j + 1] != block[j]:
                stats["excluded_no_forward_bar"] += 1
                continue
            entry_j = j + 1
            entry = float(open_[entry_j])
            stop = float(high11[j])
            risk = stop - entry
            if risk < tick * (1.0 - 1e-7):
                stats["excluded_open_beyond_stop"] += 1
                continue
            valid_indices.append(j)
            group_id = f"{symbol}:{int(r.candle_ms)}"
            sig_meta.append((
                j,
                {
                    "kind": "signal",
                    "symbol": symbol,
                    "raw_sym": str(raw_sym),
                    "group": group_id,
                    "j": j,
                    "entry_j": entry_j,
                    "candle_ms": int(r.candle_ms),
                    "close_ms": int(close_ms[j]),
                    "entry_open_ms": int(ts_arr[entry_j]),
                    "entry": entry,
                    "stop": stop,
                    "risk": risk,
                    "tick": tick,
                    "dec": dec,
                    "line_level": float(r.level),
                    "touch_high": float(r.high),
                    "a_ms": int(r.a_ms),
                    "b_ms": int(r.b_ms),
                },
            ))
            stats["valid_signals"] += 1

        taken = np.zeros(n, dtype=bool)
        for r in g.itertuples(index=False):
            rj = pos_by_ts.get(int(r.candle_ms))
            if rj is not None:
                taken[max(0, rj - 10): min(n, rj + 11)] = True

        all_idx = np.arange(n)
        has_forward = np.zeros(n, dtype=bool)
        next_open = np.full(n, np.nan)
        if n > 1:
            has_forward[:-1] = (block[:-1] == block[1:])
            next_open[:-1] = open_[1:]
        eligible_mask = (
            (~taken)
            & (all_idx - bstart >= STOP_BARS - 1)
            & has_forward
            & np.isfinite(high11)
            & ((high11 - next_open) >= tick * (1.0 - 1e-7))
        )

        for j, srow in sig_meta:
            rows.append(srow)
            cand = np.flatnonzero(
                eligible_mask
                & (~taken)
                & (block == block[j])
                & (np.abs(all_idx - j) <= CTRL_RADIUS)
            )
            draws = min(int(CFG["control"]["draws_per_signal"]), len(cand))
            if draws < int(CFG["control"]["draws_per_signal"]):
                stats["signals_with_lt2_controls"] += 1
            if draws > 0:
                chosen = rng.choice(cand, size=draws, replace=False)
                for b in chosen:
                    b = int(b)
                    taken[b] = True
                    entry_b = b + 1
                    entry_c = float(open_[entry_b])
                    stop_c = float(high11[b])
                    rows.append({
                        "kind": "control",
                        "symbol": symbol,
                        "raw_sym": str(raw_sym),
                        "group": srow["group"],
                        "j": b,
                        "entry_j": entry_b,
                        "candle_ms": int(ts_arr[b]),
                        "close_ms": int(close_ms[b]),
                        "entry_open_ms": int(ts_arr[entry_b]),
                        "entry": entry_c,
                        "stop": stop_c,
                        "risk": stop_c - entry_c,
                        "tick": tick,
                        "dec": dec,
                        "line_level": float("nan"),
                        "touch_high": float(high[b]),
                        "a_ms": 0,
                        "b_ms": 0,
                    })
                    stats["matched_controls"] += 1

    trades = pd.DataFrame(rows)
    if not trades.empty:
        trades = trades.sort_values(["symbol", "close_ms", "kind"]).reset_index(drop=True)
        trades.insert(0, "trade_id", [f"vt{r.kind[0]}{i:05d}" for i, r in enumerate(trades.itertuples(index=False))])
    return trades, stats


def run_arm(arm_name: str, r_mult: float, trades: pd.DataFrame) -> pd.DataFrame:
    out: list[pd.DataFrame] = []
    sym_cache: dict[str, tuple[pd.DataFrame, float, int]] = {}
    skipped_unreachable = {"signal": 0, "control": 0}
    for raw_sym, g in trades.groupby("raw_sym", sort=True):
        raw_sym = str(raw_sym)
        if raw_sym not in sym_cache:
            sym_cache[raw_sym] = load_merged_1h(raw_sym)
        df, tick, dec = sym_cache[raw_sym]
        pos_by_open = {int(t): i for i, t in enumerate(df["ts"])}
        entries_meta: list[dict] = []
        for r in g.itertuples(index=False):
            i = pos_by_open.get(int(r.entry_open_ms))
            if i is None:
                raise RuntimeError(f"Missing entry_open_ms {r.entry_open_ms} for {raw_sym}")
            raw_target = r.entry - r_mult * r.risk
            if raw_target <= tick * (1.0 - 1e-7):
                skipped_unreachable[str(r.kind)] += 1
                continue
            target_price = round(math.floor(raw_target / tick + 1e-8) * tick, dec)
            entries_meta.append({
                "trade_id": r.trade_id,
                "i": i,
                "block": int(df["block"].iat[i]),
                "entry": float(r.entry),
                "stop": float(r.stop),
                "risk": float(r.risk),
                "target_price": target_price,
            })

        if not entries_meta:
            continue
        eg_df = pd.DataFrame(entries_meta)
        for b, bg in eg_df.groupby("block"):
            idx = np.flatnonzero(df["block"].to_numpy() == b)
            lo = max(int(idx[0]), int(bg["i"].min()))
            hi = int(idx[-1])
            frame = df.iloc[lo: hi + 1].copy()
            frame = frame.set_index(pd.to_datetime(frame["close_ms"], unit="ms", utc=True))[
                ["open", "high", "low", "close"]
            ]
            e = pd.DataFrame({
                "trade_id": bg["trade_id"].to_numpy(),
                "entry_i": bg["i"].to_numpy() - lo,
                "side": -1,
                "entry": bg["entry"].to_numpy(),
                "stop": bg["stop"].to_numpy(),
                "risk": bg["risk"].to_numpy(),
                "target_price": bg["target_price"].to_numpy(),
                "end_i": hi - lo,
            })
            res_rows, _, _ = run_native(
                frame,
                np.full(len(frame), np.nan),
                np.zeros(len(frame)),
                e,
                POLICY,
                tick=tick,
                symbol="TKN",
                execution_minutes=60,
                entry_order_mode="market_open",
            )
            res_rows["censored"] = res_rows["reason"].eq(0)
            res_rows["hold_h"] = res_rows["exit_i"] - res_rows["entry_i"] + 1
            out.append(res_rows)

    res = pd.concat(out, ignore_index=True)
    res["arm"] = arm_name
    res["r_multiple"] = r_mult
    print(f"{arm_name} skipped_unreachable_target={skipped_unreachable}", flush=True)
    return res


def main() -> int:
    rng = np.random.default_rng(int(CFG["control"]["seed"]))
    trades, stats = build_trades(rng)
    trades.to_csv(HERE / "trades.csv", index=False)
    (HERE / "build_stats.json").write_text(json.dumps(stats, indent=2))
    print("build_stats:", json.dumps(stats, indent=2), flush=True)

    arms = [
        ("target_1_5r", 1.5),
        ("target_2_0r", 2.0),
        ("target_3_0r", 3.0),
    ]
    results = [run_arm(name, r_mult, trades) for name, r_mult in arms]
    res = pd.concat(results, ignore_index=True)
    meta_cols = ["trade_id", "kind", "symbol", "raw_sym", "group", "candle_ms", "close_ms", "line_level", "touch_high", "a_ms", "b_ms"]
    res = res.merge(trades[meta_cols], on="trade_id", how="left")
    res.to_csv(HERE / "results.csv", index=False)
    print(f"Saved {len(res)} backtest rows to {HERE / 'results.csv'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

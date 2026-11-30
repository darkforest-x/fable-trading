"""Single-variable structural ablation & realistic friction/MTM stress test
for ALTS_core52 (L3_1H_cloud + S1_tp5r) using NautilusTrader 1.231.0.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python experiments/active/exp-trendline4h-opt-ablation-20261123-v1/run_ablation.py
"""
from __future__ import annotations

from decimal import Decimal
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE_EXP = ROOT / "experiments/active/exp-trendline4h-reclaim-matrix-20261123-v1"
sys.path.insert(0, str(ROOT))

from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native  # noqa: E402

CFG = json.loads((HERE / "config.json").read_text())
H1_MS = 3_600_000
H4_MS = 4 * H1_MS
CUTOFF_MS = 1794225600000

MAKER_FEE = float(CFG["costs"]["maker_fee"])
TAKER_FEE = float(CFG["costs"]["taker_fee"])

STRUCT_POLICY = ExitPolicy(
    opposite_hour_exit=True,
    hour_exit_from_entry=True,
    round_trip_cost=0.0,
    fill_maker_fee=MAKER_FEE,
    fill_taker_fee=TAKER_FEE,
)


def align_tick(val: float, tick: float, dec: int, mode: str = "nearest") -> float:
    q = val / tick
    if mode == "floor":
        return round(math.floor(q + 1e-8) * tick, dec)
    if mode == "ceil":
        return round(math.ceil(q - 1e-8) * tick, dec)
    return round(round(q) * tick, dec)


def load_alt_1h(kf: Path) -> tuple[str, pd.DataFrame, float, int]:
    base = kf.name.split("_")[1]
    df15 = pd.read_csv(kf, usecols=["ts", "open", "high", "low", "close"])
    df15["ts"] = df15["ts"].astype(np.int64)
    for col in ("open", "high", "low", "close"):
        df15[col] = df15[col].astype(float)
    df15 = df15.sort_values("ts").drop_duplicates("ts")
    df15["ts1"] = (df15["ts"] // H1_MS) * H1_MS

    g1 = df15.groupby("ts1", as_index=False).agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), cnt=("ts", "count")
    )
    g1 = g1[g1["cnt"] == 4].rename(columns={"ts1": "ts"})[["ts", "open", "high", "low", "close"]]

    h1_frames = [g1]
    for d in (
        ROOT / "data/crypto/market/okx_swap_1h_windows_20261109",
        ROOT / "experiments/active/exp-trendline4h-v19-touch-short-20261117-v1/cache_1h",
    ):
        p = d / f"okx_{base}_USDT_SWAP_1H.csv"
        if p.exists():
            h1_frames.insert(0, pd.read_csv(p)[["ts", "open", "high", "low", "close"]])
    g1 = pd.concat(h1_frames, ignore_index=True)
    g1["ts"] = g1["ts"].astype(np.int64)
    g1 = g1[g1["ts"] + H1_MS <= CUTOFF_MS].drop_duplicates("ts", keep="first").sort_values("ts").reset_index(drop=True)

    min_px = float(g1["low"].min())
    dec = 6 if min_px < 0.01 else (5 if min_px < 0.1 else (4 if min_px < 10 else (3 if min_px < 100 else 2)))
    tick = float(Decimal(10) ** -dec)
    for col in ("open", "high", "low", "close"):
        g1[col] = np.round(g1[col].astype(float) / tick) * tick

    g1["close_ms"] = g1["ts"] + H1_MS
    ts = g1["ts"].to_numpy(np.int64)
    brk = np.flatnonzero(np.diff(ts) != H1_MS) + 1
    block = np.zeros(len(g1), np.int64)
    block[brk] = 1
    g1["block"] = np.cumsum(block)
    return base, g1, tick, dec


def run_nautilus_L3_uncapped(trades_df: pd.DataFrame, sym_1h: dict[str, tuple[pd.DataFrame, float, int]], max_hold_h: int = 2400) -> pd.DataFrame:
    """Run NautilusTrader 1.231.0 ONLY for L3_1h_break_btc_bull_long (signal + control) with uncapped cloud exit."""
    l3_tr = trades_df[(trades_df["tier"] == "ALTS_core52") & (trades_df["scenario"] == "L3_1h_break_btc_bull_long")].copy()
    struct_rows: list[pd.DataFrame] = []

    for base, g in l3_tr.groupby("raw_sym", sort=True):
        df, tick, dec = sym_1h[str(base)]
        c1 = df["close"].to_numpy(float)
        e20 = pd.Series(c1).ewm(span=20, adjust=False).mean().to_numpy()
        e50 = pd.Series(c1).ewm(span=50, adjust=False).mean().to_numpy()
        cloud_side = np.where(e20 > e50, 1.0, -1.0)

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

    out = pd.concat(struct_rows, ignore_index=True)
    out["exit_arm"] = f"h1_cloud_exit_{max_hold_h}h"
    meta_cols = ["trade_id", "scenario", "tier", "kind", "symbol", "raw_sym", "group", "confirm_close_ms"]
    out = out.merge(l3_tr[meta_cols], on="trade_id", how="left")
    out["year"] = pd.to_datetime(out["confirm_close_ms"], unit="ms").dt.year
    return out


def apply_friction_bp(df: pd.DataFrame, mkt_slip_bp: float = 0.0, long_fund_8h_bp: float = 0.0, short_fund_8h_bp: float = 0.0) -> pd.DataFrame:
    """Return copy with conservative slippage & funding deducted from net_notional_bp (and net_r)."""
    d = df.copy()
    # Entry is always market/taker for both L3 and S1 -> 1x mkt_slip_bp
    # Exit is limit maker ONLY when reason == 4 (tp_5r limit fill); stop/cloud/timeout exits are market -> 1x mkt_slip_bp
    exit_is_mkt = (d["reason"].astype(int) != 4).astype(float)
    slip_bp = mkt_slip_bp * (1.0 + exit_is_mkt)

    n_fund = np.floor(np.maximum(0.0, d["hold_h"].to_numpy(float)) / 8.0)
    fund_bp = np.where(d["side"].to_numpy(int) == 1, n_fund * long_fund_8h_bp, n_fund * short_fund_8h_bp)

    total_drag_bp = slip_bp + fund_bp
    d["eff_notional_bp"] = d["net_notional_bp"].to_numpy(float) - total_drag_bp
    risk_bp = (d["risk"].to_numpy(float) / d["entry"].to_numpy(float)) * 10000.0
    d["eff_net_r"] = d["net_r"].to_numpy(float) - total_drag_bp / np.maximum(risk_bp, 1.0)
    return d


def sim_portfolio(
    trades_df: pd.DataFrame,
    *,
    mode: str = "risk",
    slots: int = 6,
    long_risk_pct: float = 0.015,
    short_risk_pct: float = 0.015,
    max_slot_notional_x: float = 0.75,
    leverage: float = 3.0,
    max_short_slots: int | None = None,
    burst_cap_per_4h: int | None = None,
    burst_rank_mode: str = "natural",  # "natural" or "stop_near_3pct"
    init_eq: float = 1000.0,
) -> tuple[dict, pd.DataFrame]:
    t = trades_df.copy()
    t["entry_ms"] = t["confirm_close_ms"].astype(np.int64)
    t["exit_ms"] = t["entry_ms"] + np.maximum(1, t["hold_h"].astype(np.int64)) * H1_MS
    t["risk_frac"] = t["risk"].to_numpy(float) / t["entry"].to_numpy(float)
    t["stop_dist_score"] = np.abs(t["risk_frac"] * 100.0 - 3.0)

    if burst_rank_mode == "stop_near_3pct":
        t = t.sort_values(["entry_ms", "stop_dist_score", "symbol", "scenario"]).reset_index(drop=True)
    else:
        t = t.sort_values(["entry_ms", "symbol", "scenario"]).reset_index(drop=True)

    cash_eq = init_eq
    peak_eq = init_eq
    max_dd_pct = 0.0
    open_pos: list[dict] = []
    taken: list[dict] = []
    skipped_busy = 0
    skipped_burst = 0
    skipped_short_cap = 0
    skipped_sym = 0
    yearly_eq: dict[int, float] = {}
    bucket_counts: dict[tuple[int, int], int] = {}

    def settle_until(ts_ms: int):
        nonlocal cash_eq, peak_eq, max_dd_pct, open_pos
        closing = [p for p in open_pos if p["exit_ms"] <= ts_ms]
        closing.sort(key=lambda x: (x["exit_ms"], x["seq"]))
        for p in closing:
            cash_eq = max(0.0, cash_eq + p["pnl_u"])
            if cash_eq > peak_eq:
                peak_eq = cash_eq
            dd = (peak_eq - cash_eq) / peak_eq * 100.0 if peak_eq > 0 else 100.0
            if dd > max_dd_pct:
                max_dd_pct = dd
            p["eq_after"] = cash_eq
            p["dd_after"] = dd
            yr = pd.to_datetime(p["exit_ms"], unit="ms").year
            yearly_eq[yr] = cash_eq
        open_pos = [p for p in open_pos if p["exit_ms"] > ts_ms]

    seq = 0
    for r in t.itertuples(index=False):
        em = int(r.entry_ms)
        settle_until(em)
        if cash_eq <= 1.0:
            break
        if len(open_pos) >= slots:
            skipped_busy += 1
            continue
        if any(p["symbol"] == r.symbol for p in open_pos):
            skipped_sym += 1
            continue
        side = int(r.side)
        if max_short_slots is not None and side == -1:
            n_short_open = sum(1 for p in open_pos if p["side"] == -1)
            if n_short_open >= max_short_slots:
                skipped_short_cap += 1
                continue
        if burst_cap_per_4h is not None:
            bkey = (em // H4_MS, side)
            if bucket_counts.get(bkey, 0) >= burst_cap_per_4h:
                skipped_burst += 1
                continue
            bucket_counts[bkey] = bucket_counts.get(bkey, 0) + 1

        if mode == "risk":
            rp = long_risk_pct if side == 1 else short_risk_pct
            target_notional = (cash_eq * rp) / max(float(r.risk_frac), 1e-4)
            notional = min(target_notional, cash_eq * max_slot_notional_x)
            margin = notional / leverage
        else:
            margin = cash_eq / slots
            notional = margin * leverage

        bp = float(getattr(r, "eff_notional_bp", r.net_notional_bp))
        pnl = notional * (bp / 10000.0)
        if pnl < -margin:
            pnl = -margin

        seq += 1
        rec = {
            "seq": seq,
            "trade_id": r.trade_id,
            "raw_sym": r.raw_sym,
            "symbol": r.symbol,
            "side": side,
            "entry_ms": em,
            "exit_ms": int(r.exit_ms),
            "entry": float(r.entry),
            "exit_price": float(r.exit_price),
            "stop": float(r.stop),
            "notional": notional,
            "margin": margin,
            "pnl_u": pnl,
            "eff_net_r": float(getattr(r, "eff_net_r", r.net_r)),
            "reason": int(r.reason),
            "hold_h": int(r.hold_h),
        }
        open_pos.append(rec)
        taken.append(rec)

    settle_until(10**18)
    tdf = pd.DataFrame(taken)
    years = 4.86  # 2022-01 to 2026-11
    cagr = ((cash_eq / init_eq) ** (1.0 / years) - 1.0) * 100.0 if cash_eq > 0 else -100.0
    calmar = cagr / max(max_dd_pct, 0.1)
    summary = {
        "final_u": round(cash_eq, 1),
        "mult": round(cash_eq / init_eq, 2),
        "cagr_pct": round(cagr, 1),
        "realized_dd_pct": round(max_dd_pct, 1),
        "calmar": round(calmar, 2),
        "taken": len(tdf),
        "long_n": int((tdf["side"] == 1).sum()) if len(tdf) else 0,
        "short_n": int((tdf["side"] == -1).sum()) if len(tdf) else 0,
        "win_pct": round(float((tdf["pnl_u"] > 0).mean() * 100.0), 1) if len(tdf) else 0.0,
        "skip_busy": skipped_busy,
        "skip_burst": skipped_burst,
        "skip_short": skipped_short_cap,
        "yearly": {int(k): int(round(v, 0)) for k, v in sorted(yearly_eq.items())},
    }
    return summary, tdf


def compute_hourly_mtm_dd(tdf: pd.DataFrame, sym_1h: dict[str, tuple[pd.DataFrame, float, int]], init_eq: float = 1000.0) -> dict:
    """Compute true hourly Mark-to-Market equity & worst intrabar concurrent drawdown across open positions."""
    if tdf.empty:
        return {"mtm_close_dd_pct": 0.0, "mtm_worst_dd_pct": 0.0}

    # Build fast lookup dicts of (close_ms -> (low, high, close)) only for traded symbols
    needed_syms = sorted(tdf["raw_sym"].unique())
    px_lookup: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    for s in needed_syms:
        df = sym_1h[s][0]
        px_lookup[s] = (
            df["close_ms"].to_numpy(np.int64),
            df["low"].to_numpy(float),
            df["high"].to_numpy(float),
            df["close"].to_numpy(float),
        )

    t_min = int(tdf["entry_ms"].min())
    t_max = int(tdf["exit_ms"].max())
    # Evaluate on unified 1H grid
    grid = np.arange(t_min, t_max + H1_MS, H1_MS, dtype=np.int64)
    n_grid = len(grid)

    # Realized equity step function on grid
    realized = np.full(n_grid, init_eq, dtype=float)
    exit_idx = np.clip((tdf["exit_ms"].to_numpy(np.int64) - t_min) // H1_MS, 0, n_grid - 1)
    realized_delta = np.zeros(n_grid, dtype=float)
    np.add.at(realized_delta, exit_idx, tdf["pnl_u"].to_numpy(float))
    realized += np.cumsum(realized_delta)

    # Add unrealized PnL for each open trade during [entry_ms, exit_ms)
    unreal_close = np.zeros(n_grid, dtype=float)
    unreal_worst = np.zeros(n_grid, dtype=float)

    for r in tdf.itertuples(index=False):
        i0 = int((r.entry_ms - t_min) // H1_MS)
        i1 = int((r.exit_ms - t_min) // H1_MS)
        if i1 <= i0 + 1:
            continue
        cm, lo, hi, cl = px_lookup[str(r.raw_sym)]
        # Align timestamps within (entry_ms, exit_ms)
        sub_grid = grid[i0 + 1: i1]
        pos = np.searchsorted(cm, sub_grid)
        valid = (pos < len(cm)) & (cm[np.minimum(pos, len(cm) - 1)] == sub_grid)
        if not np.any(valid):
            continue
        g_idx = (i0 + 1) + np.flatnonzero(valid)
        p_idx = pos[valid]
        side = int(r.side)
        entry = float(r.entry)
        notional = float(r.notional)
        margin = float(r.margin)

        c_pnl = notional * side * (cl[p_idx] - entry) / entry
        # Conservative adverse price clamped at protective stop so intrabar worst doesn't exceed stop
        if side == 1:
            adv_px = np.maximum(lo[p_idx], float(r.stop))
        else:
            adv_px = np.minimum(hi[p_idx], float(r.stop))
        w_pnl = notional * side * (adv_px - entry) / entry

        unreal_close[g_idx] += np.maximum(-margin, c_pnl)
        unreal_worst[g_idx] += np.maximum(-margin, w_pnl)

    eq_close = np.maximum(0.0, realized + unreal_close)
    eq_worst = np.maximum(0.0, realized + unreal_worst)

    peak_c = np.maximum.accumulate(eq_close)
    dd_c = float(np.max((peak_c - eq_close) / np.maximum(peak_c, 1e-9)) * 100.0)

    # Worst intrabar drawdown measured relative to running close peak
    dd_w = float(np.max((peak_c - eq_worst) / np.maximum(peak_c, 1e-9)) * 100.0)
    worst_i = int(np.argmax((peak_c - eq_worst) / np.maximum(peak_c, 1e-9)))
    worst_dt = pd.to_datetime(int(grid[worst_i]), unit="ms", utc=True).strftime("%Y-%m-%d %H:%M UTC")
    return {
        "mtm_close_dd_pct": round(dd_c, 1),
        "mtm_worst_dd_pct": round(dd_w, 1),
        "mtm_worst_dt": worst_dt,
    }


def main() -> int:
    t0 = time.time()
    print("1. Loading frozen baseline trades & results + 52 altcoin 1H series...", flush=True)
    base_res = pd.read_csv(BASE_EXP / "results.csv", low_memory=False)
    base_tr = pd.read_csv(BASE_EXP / "trades.csv", low_memory=False)

    kd_files = sorted((ROOT / "data/crypto/market/kline_deep").glob("okx_*_USDT_SWAP_15m_*.csv"))
    sym_1h: dict[str, tuple[pd.DataFrame, float, int]] = {}
    for kf in kd_files:
        base = kf.name.split("_")[1]
        if base in ("BTC", "ETH"):
            continue
        sym, g1, tick, dec = load_alt_1h(kf)
        sym_1h[sym] = (g1, tick, dec)
    print(f"   Loaded {len(sym_1h)} altcoins in {time.time() - t0:.1f}s", flush=True)

    # 2. Single-variable NautilusTrader run: uncapped L3 1H cloud exit (2400h = 100 days)
    print("2. Running NautilusTrader 1.231.0 for Variable A (L3 uncapped 1H cloud exit, 2400h)...", flush=True)
    t_nt = time.time()
    l3_uncap_all = run_nautilus_L3_uncapped(base_tr, sym_1h, max_hold_h=2400)
    l3_uncap_all.to_csv(HERE / "l3_uncapped_2400h_results.csv", index=False)
    print(f"   Finished NautilusTrader ({len(l3_uncap_all)} executions) in {time.time() - t_nt:.2f}s", flush=True)

    # Compare L3 signal vs 1:2 control (240h vs 2400h)
    l3_240 = base_res[(base_res.tier == "ALTS_core52") & (base_res.scenario == "L3_1h_break_btc_bull_long") & (base_res.exit_arm == "h1_cloud_exit")]
    def l3_stats(df, label):
        s = df[df.kind == "signal"]
        c = df[df.kind == "control"]
        return {
            "arm": label,
            "n_sig": int(len(s)),
            "win_pct": round(float((s.net_r > 0).mean() * 100.0), 1),
            "mean_r": round(float(s.net_r.mean()), 3),
            "sum_r": round(float(s.net_r.sum()), 2),
            "mean_bp": round(float(s.net_notional_bp.mean()), 1),
            "ctrl_mean_r": round(float(c.net_r.mean()), 3),
            "excess_r": round(float(s.net_r.mean() - c.net_r.mean()), 3),
            "timeout_n": int((s.reason == 0).sum()),
            "max_hold_h": int(s.hold_h.max()),
        }

    s_240 = l3_stats(l3_240, "L3_240h_baseline")
    s_2400 = l3_stats(l3_uncap_all, "L3_2400h_uncapped")
    print("\n=== Single-Variable A: L3 Independent Trade Stats (NautilusTrader) ===")
    print(json.dumps([s_240, s_2400], indent=2))

    # Show specifically which trades changed between 240h and 2400h
    s240_sig = l3_240[l3_240.kind == "signal"][["trade_id", "raw_sym", "hold_h", "net_r", "net_notional_bp", "reason"]].rename(
        columns={"hold_h": "hold_240", "net_r": "r_240", "net_notional_bp": "bp_240", "reason": "reason_240"}
    )
    s2400_sig = l3_uncap_all[l3_uncap_all.kind == "signal"][["trade_id", "hold_h", "net_r", "net_notional_bp", "reason"]].rename(
        columns={"hold_h": "hold_2400", "net_r": "r_2400", "net_notional_bp": "bp_2400", "reason": "reason_2400"}
    )
    diff = s240_sig.merge(s2400_sig, on="trade_id")
    changed = diff[np.abs(diff["r_2400"] - diff["r_240"]) > 1e-6]
    print(f"\nTrades affected by removing 240h cap: {len(changed)} / {len(diff)}")
    if len(changed):
        print(changed.to_string(index=False))

    # Prepare signal pools
    l3_sig_240 = l3_240[l3_240.kind == "signal"].copy()
    l3_sig_2400 = l3_uncap_all[l3_uncap_all.kind == "signal"].copy()
    s1_sig = base_res[(base_res.kind == "signal") & (base_res.tier == "ALTS_core52") & (base_res.scenario == "S1_4h_break_reclaim_short") & (base_res.exit_arm == "tp_5r")].copy()

    combo_240 = pd.concat([l3_sig_240, s1_sig], ignore_index=True)
    combo_2400 = pd.concat([l3_sig_2400, s1_sig], ignore_index=True)

    # 3. Run clean Single-Variable Portfolio Ablation (anchor: Risk 1.5%, 6 slots, max_slot 0.75x) + compare 3x3
    print("\n3. Running Single-Variable Portfolio Ablation + Hourly MTM Drawdown...", flush=True)
    ablation_specs = [
        ("V0_基线_3份3倍", combo_240, dict(mode="fixed_slot", slots=3, leverage=3.0)),
        ("V0_基线_等风险1.5%", combo_240, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.015, max_slot_notional_x=0.75, leverage=3.0)),
        ("V1_A_去L3十天上限(3份3倍)", combo_2400, dict(mode="fixed_slot", slots=3, leverage=3.0)),
        ("V1_A_去L3十天上限(等风险1.5%)", combo_2400, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.015, max_slot_notional_x=0.75, leverage=3.0)),
        ("V2_B1_4H同向限1槽_自然序(等风险1.5%)", combo_240, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.015, max_slot_notional_x=0.75, leverage=3.0, burst_cap_per_4h=1, burst_rank_mode="natural")),
        ("V2_B2_4H同向限1槽_紧凑止损优先(等风险1.5%)", combo_240, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.015, max_slot_notional_x=0.75, leverage=3.0, burst_cap_per_4h=1, burst_rank_mode="stop_near_3pct")),
        ("V3_C1_主多辅空_L1.5%_S0.75%_空限2槽", combo_240, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.0075, max_slot_notional_x=0.75, leverage=3.0, max_short_slots=2)),
        ("V3_C2_纯做多L3_240h(等风险1.5%)", l3_sig_240, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.0, max_slot_notional_x=0.75, leverage=3.0)),
        ("V3_C3_纯做多L3_去上限(等风险1.5%)", l3_sig_2400, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.0, max_slot_notional_x=0.75, leverage=3.0)),
        # Combined candidate using only verified structural upgrades
        ("V4_组合候选_A+B1+C1(等风险1.5%/0.75%)", combo_2400, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.0075, max_slot_notional_x=0.75, leverage=3.0, max_short_slots=2, burst_cap_per_4h=1, burst_rank_mode="natural")),
        ("V4_组合候选_A+B2+C1(等风险1.5%/0.75%)", combo_2400, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.0075, max_slot_notional_x=0.75, leverage=3.0, max_short_slots=2, burst_cap_per_4h=1, burst_rank_mode="stop_near_3pct")),
        ("V4_组合候选_A+B1+C1_降风险版(1.2%/0.6%)", combo_2400, dict(mode="risk", slots=6, long_risk_pct=0.012, short_risk_pct=0.006, max_slot_notional_x=0.60, leverage=3.0, max_short_slots=2, burst_cap_per_4h=1, burst_rank_mode="natural")),
    ]

    ablation_rows = []
    for name, pool, kw in ablation_specs:
        summ, tdf = sim_portfolio(pool, **kw)
        mtm = compute_hourly_mtm_dd(tdf, sym_1h)
        row = {"arm": name, **summ, **mtm}
        ablation_rows.append(row)
        print(
            f"  [{name:38s}] 1kU->{row['final_u']:10,.1f}U ({row['mult']:6.2f}x) | "
            f"平仓DD={row['realized_dd_pct']:4.1f}% | 盘中MTM_DD={row['mtm_worst_dd_pct']:4.1f}% | "
            f"Calmar={row['calmar']:4.2f} | N={row['taken']:3d} | 年底={row['yearly']}"
        )

    # 4. Realistic Friction Stress Test (Slippage + Funding) on key candidates
    print("\n4. Running Realistic Friction Stress Tests (Slippage + Funding)...", flush=True)
    stress_profiles = [
        ("0_仅OKX真实费率(0滑点/0资金费)", 0.0, 0.0, 0.0),
        ("1_保守滑点(市价单边10bp)", 10.0, 0.0, 0.0),
        ("2_重度压测(市价15bp+多1bp/8h+空0.5bp/8h)", 15.0, 1.0, 0.5),
    ]
    stress_targets = [
        ("V0_基线_3份3倍", combo_240, dict(mode="fixed_slot", slots=3, leverage=3.0)),
        ("V0_基线_等风险1.5%", combo_240, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.015, max_slot_notional_x=0.75, leverage=3.0)),
        ("V4_组合_A+B1+C1(1.5%/0.75%)", combo_2400, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.0075, max_slot_notional_x=0.75, leverage=3.0, max_short_slots=2, burst_cap_per_4h=1, burst_rank_mode="natural")),
        ("V4_组合_A+B1+C1_稳健(1.2%/0.6%)", combo_2400, dict(mode="risk", slots=6, long_risk_pct=0.012, short_risk_pct=0.006, max_slot_notional_x=0.60, leverage=3.0, max_short_slots=2, burst_cap_per_4h=1, burst_rank_mode="natural")),
        ("V3_纯做多L3_去上限(1.5%)", l3_sig_2400, dict(mode="risk", slots=6, long_risk_pct=0.015, short_risk_pct=0.0, max_slot_notional_x=0.75, leverage=3.0)),
    ]

    stress_rows = []
    for tname, pool, kw in stress_targets:
        for pname, slip, lf, sf in stress_profiles:
            p_drag = apply_friction_bp(pool, mkt_slip_bp=slip, long_fund_8h_bp=lf, short_fund_8h_bp=sf)
            summ, tdf = sim_portfolio(p_drag, **kw)
            mtm = compute_hourly_mtm_dd(tdf, sym_1h)
            r = {"strategy": tname, "stress": pname, **summ, **mtm}
            stress_rows.append(r)
            print(
                f"  [{tname:30s}] [{pname:34s}] -> {r['final_u']:9,.1f}U ({r['mult']:6.2f}x) | "
                f"平仓DD={r['realized_dd_pct']:4.1f}% | 盘中MTM_DD={r['mtm_worst_dd_pct']:4.1f}% | 胜率={r['win_pct']:4.1f}%"
            )

    pd.DataFrame(ablation_rows).to_csv(HERE / "ablation_summary.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(stress_rows).to_csv(HERE / "stress_summary.csv", index=False, encoding="utf-8-sig")
    (HERE / "summary.json").write_text(json.dumps({
        "elapsed_sec": round(time.time() - t0, 2),
        "l3_independent_compare": [s_240, s_2400],
        "l3_changed_trades_count": int(len(changed)),
        "ablation": ablation_rows,
        "stress": stress_rows,
    }, indent=2, ensure_ascii=False))
    print(f"\nDone in {time.time() - t0:.1f}s! Outputs saved to {HERE}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

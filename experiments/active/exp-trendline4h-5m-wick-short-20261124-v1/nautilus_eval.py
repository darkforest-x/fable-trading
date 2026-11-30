#!/usr/bin/env python3
"""Unified NautilusTrader 1.231.0 evaluation library for exp-trendline4h-5m-wick-short-20261124-v1.

Strictly executes all fills, protective stops, resting limit targets, breakeven ratchets,
and timed exits through `yoyo.layers.l3_backtest.nautilus_independent.run_native`.
Must be executed with `/Users/zhangzc/.local/bin/nautilus-python`.
"""
from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass, replace
from decimal import Decimal
import math
import os
import sys
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native  # noqa: E402

CACHE_DIR = HERE / "cache_windows"
FIVE_MINUTE_MS = 5 * 60 * 1000
MAKER_FEE = 0.0002
TAKER_FEE = 0.0005


@dataclass(frozen=True)
class ArmSpec:
    name: str
    # Signal filter predicate on signal row dict (controls automatically follow their parent group_id!)
    filter_fn: Callable[[pd.DataFrame], pd.Series] | None = None
    # Entry mode:
    #   "close": trigger 5m close market short
    #   "confirm_break_low": wait up to `confirm_bars` 5m bars for close < trigger_low without exceeding trigger_high
    #   "confirm_red_1b": next 1st 5m bar closes red (close < open and close < trigger_close) without exceeding trigger_high
    #   "limit_retest": resting Maker limit short placed at close + limit_retrace * (high - close), valid `limit_expire_bars`
    #   "limit_at_line": resting Maker limit short placed at trendline level (when level > close), valid `limit_expire_bars`
    entry_kind: str = "close"
    confirm_bars: int = 3
    limit_retrace: float = 0.35
    limit_expire_bars: int = 6
    # Stop mode:
    #   "wick_high": exact trigger 5m high
    #   "wick_atr": trigger 5m high + stop_mult * atr5m
    #   "wick_pct": trigger 5m high * (1 + stop_mult)
    stop_kind: str = "wick_high"
    stop_mult: float = 0.0
    # Exit mode:
    #   "fixed_r": native resting limit target at entry - target_r * risk
    #   "runup_retrace": native resting limit target at entry - target_retrace * (high - low_4h)
    #   "be_fixed_r": touch breakeven at `be_r` + fixed limit target at `target_r`
    #   "h1_cloud": 1H EMA20/50 bullish cloud exit from entry (no fixed cap)
    exit_kind: str = "fixed_r"
    target_r: float = 2.0
    target_retrace: float = 0.50
    be_r: float | None = None
    max_hold_bars: int = 864  # 72h default
    intrabar_path: str = "OHLC"


def _round_up(val: float, tick: float, dec: int) -> float:
    return round(math.ceil(val / tick - 1e-9) * tick, dec)


def _round_down(val: float, tick: float, dec: int) -> float:
    return round(math.floor(val / tick + 1e-9) * tick, dec)


def _window_tick(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, base_dec: int) -> tuple[float, int]:
    """Infer exact decimal precision covering EVERY OHLC value in this slice so Nautilus tick-grid checks never fail."""
    best = base_dec
    for arr in (o, h, l, c):
        for v in arr:
            s = f"{float(v):.10f}".rstrip("0").rstrip(".")
            if "." in s:
                d = len(s.split(".")[1])
                if d > best:
                    best = d
    best = min(best, 8)
    return float(Decimal(10) ** -best), best


def _compute_h1_cloud_dir(ts_ms: np.ndarray, close: np.ndarray) -> np.ndarray:
    """Compute causal 1H EMA20 vs EMA50 direction (+1 bull, -1 bear) only at 1H close bars (else 0)."""
    n = len(ts_ms)
    hour_dir = np.zeros(n, dtype=np.int8)
    close_ms = ts_ms + FIVE_MINUTE_MS
    is_h1_close = (close_ms % 3_600_000) == 0
    h1_idx = np.flatnonzero(is_h1_close)
    if len(h1_idx) < 5:
        return hour_dir
    h1_c = close[h1_idx]
    ema20 = pd.Series(h1_c).ewm(span=20, adjust=False).mean().to_numpy()
    ema50 = pd.Series(h1_c).ewm(span=50, adjust=False).mean().to_numpy()
    for pos, e20, e50 in zip(h1_idx, ema20, ema50):
        hour_dir[pos] = 1 if e20 > e50 else -1
    return hour_dir


def _run_symbol_group(args: tuple[str, pd.DataFrame, ArmSpec]) -> dict[str, Any]:
    sym, g, spec = args
    npz_path = CACHE_DIR / f"{sym}.npz"
    if not npz_path.exists():
        return {"rows": [], "opps": []}
    npz = np.load(npz_path)

    use_limit = spec.entry_kind in ("limit_retest", "limit_at_line")
    if spec.exit_kind == "h1_cloud":
        policy = ExitPolicy(
            trail_arm_r=1000.0,
            opposite_hour_exit=True,
            hour_exit_from_entry=True,
            round_trip_cost=0.0,
            fill_maker_fee=MAKER_FEE,
            fill_taker_fee=TAKER_FEE,
        )
    elif spec.exit_kind == "be_fixed_r":
        policy = ExitPolicy(
            trail_arm_r=float("inf"),
            opposite_hour_exit=False,
            round_trip_cost=0.0,
            target_from_entry=True,
            breakeven_r=spec.be_r,
            breakeven_on_touch=True,
            breakeven_includes_cost=False,
            intrabar_path=spec.intrabar_path,
            monotone_segments=True,
            fill_maker_fee=MAKER_FEE,
            fill_taker_fee=TAKER_FEE,
        )
    else:
        policy = ExitPolicy(
            trail_arm_r=float("inf"),
            opposite_hour_exit=False,
            round_trip_cost=0.0,
            target_from_entry=True,
            intrabar_path=spec.intrabar_path,
            monotone_segments=True,
            fill_maker_fee=MAKER_FEE,
            fill_taker_fee=TAKER_FEE,
        )

    out_rows: list[pd.DataFrame] = []
    opp_rows: list[dict[str, Any]] = []
    skipped_unconfirmed = 0

    for r in g.itertuples(index=False):
        eid = str(r.event_id)
        if eid not in npz:
            continue
        mat = npz[eid]
        ts = mat[:, 0].astype(np.int64)
        o, h, l, c = mat[:, 1], mat[:, 2], mat[:, 3], mat[:, 4]
        w_idx = int(r.win_idx)
        n_bars = len(ts)
        if w_idx >= n_bars - 2:
            continue
        # Slice precision will be determined strictly over the exact frame fed into Nautilus
        pre_end = min(n_bars - 1, w_idx + spec.max_hold_bars + spec.confirm_bars + spec.limit_expire_bars)
        pre_lo = 0 if spec.exit_kind == "h1_cloud" else w_idx
        tick, dec = _window_tick(
            o[pre_lo : pre_end + 1],
            h[pre_lo : pre_end + 1],
            l[pre_lo : pre_end + 1],
            c[pre_lo : pre_end + 1],
            int(r.dec),
        )

        trig_high = float(h[w_idx])
        trig_low = float(l[w_idx])
        trig_close = float(c[w_idx])

        # 1. Determine stop price (strictly causal from trigger bar; matched controls mirror paired signal's exact % risk!)
        is_ctrl = (str(r.kind) == "control")
        if is_ctrl and hasattr(r, "paired_risk_pct") and math.isfinite(float(r.paired_risk_pct)) and float(r.paired_risk_pct) > 0:
            raw_stop = trig_close * (1.0 + float(r.paired_risk_pct))
            stop_px = _round_up(raw_stop, tick, dec)
            entry_i = w_idx
            entry_px = trig_close
            expire_i = -1
        else:
            if spec.stop_kind == "wick_high":
                raw_stop = trig_high
            elif spec.stop_kind == "wick_atr":
                raw_stop = trig_high + spec.stop_mult * float(r.atr5m)
            elif spec.stop_kind == "wick_pct":
                raw_stop = trig_high * (1.0 + spec.stop_mult)
            else:
                raise ValueError(f"Unknown stop_kind {spec.stop_kind}")
            stop_px = _round_up(raw_stop, tick, dec)

            # 2. Determine causal entry bar & price
            entry_i = w_idx
            entry_px = trig_close
            expire_i = -1

            if spec.entry_kind == "close":
                entry_i = w_idx
                entry_px = trig_close
            elif spec.entry_kind == "confirm_break_low":
                found = -1
                hi_bound = min(n_bars - 2, w_idx + spec.confirm_bars)
                for k in range(w_idx + 1, hi_bound + 1):
                    if h[k] > stop_px:
                        break  # invalidated before confirmation
                    if c[k] < trig_low:
                        found = k
                        break
                if found < 0:
                    skipped_unconfirmed += 1
                    opp_rows.append({"event_id": eid, "kind": str(r.kind), "status": "unconfirmed"})
                    continue
                entry_i = found
                entry_px = float(c[found])
            elif spec.entry_kind == "confirm_red_1b":
                k = w_idx + 1
                if k >= n_bars - 1 or h[k] > stop_px or not (c[k] < o[k] and c[k] < trig_close):
                    skipped_unconfirmed += 1
                    opp_rows.append({"event_id": eid, "kind": str(r.kind), "status": "unconfirmed"})
                    continue
                entry_i = k
                entry_px = float(c[k])
            elif spec.entry_kind == "limit_retest":
                raw_lim = trig_close + spec.limit_retrace * (trig_high - trig_close)
                lim_px = _round_up(raw_lim, tick, dec)
                if lim_px < trig_close + tick * (1.0 - 1e-6) or lim_px >= stop_px - tick * (1.0 - 1e-6):
                    skipped_unconfirmed += 1
                    opp_rows.append({"event_id": eid, "kind": str(r.kind), "status": "invalid_limit"})
                    continue
                entry_i = w_idx
                entry_px = lim_px
                expire_i = min(n_bars - 2, w_idx + spec.limit_expire_bars)
            elif spec.entry_kind == "limit_at_line":
                if math.isfinite(float(r.level)):
                    raw_lim = float(r.level)
                else:
                    raw_lim = trig_close + 0.35 * (trig_high - trig_close)
                lim_px = _round_up(raw_lim, tick, dec)
                if lim_px < trig_close + tick * (1.0 - 1e-6) or lim_px >= stop_px - tick * (1.0 - 1e-6):
                    skipped_unconfirmed += 1
                    opp_rows.append({"event_id": eid, "kind": str(r.kind), "status": "invalid_limit"})
                    continue
                entry_i = w_idx
                entry_px = lim_px
                expire_i = min(n_bars - 2, w_idx + spec.limit_expire_bars)
            else:
                raise ValueError(f"Unknown entry_kind {spec.entry_kind}")

        # Ensure stop > entry by at least 2 ticks
        if stop_px <= entry_px + 1.5 * tick:
            opp_rows.append({"event_id": eid, "kind": str(r.kind), "status": "zero_risk"})
            continue
        risk = stop_px - entry_px

        # 3. Determine exit target & horizon
        row_use_limit = use_limit and (not is_ctrl)
        end_i = min(n_bars - 1, entry_i + spec.max_hold_bars)
        if row_use_limit and end_i <= expire_i:
            continue
        if end_i <= entry_i:
            continue

        # Slice frame tightly to [frame_lo .. end_i] so Nautilus runs in <1ms per trade!
        frame_lo = 0 if spec.exit_kind == "h1_cloud" else entry_i
        sub_ts = ts[frame_lo : end_i + 1]
        sub_o = o[frame_lo : end_i + 1]
        sub_h = h[frame_lo : end_i + 1]
        sub_l = l[frame_lo : end_i + 1]
        sub_c = c[frame_lo : end_i + 1]

        close_dt = pd.to_datetime(sub_ts + FIVE_MINUTE_MS, unit="ms", utc=True)
        frame = pd.DataFrame({"open": sub_o, "high": sub_h, "low": sub_l, "close": sub_c}, index=close_dt)

        rel_entry = entry_i - frame_lo
        rel_end = end_i - frame_lo
        entry_dict: dict[str, Any] = {
            "trade_id": eid,
            "entry_i": rel_entry,
            "side": -1,
            "entry": entry_px,
            "stop": stop_px,
            "risk": risk,
            "end_i": rel_end,
        }
        if row_use_limit:
            entry_dict["expire_i"] = expire_i - frame_lo

        if spec.exit_kind != "h1_cloud":
            if spec.exit_kind == "runup_retrace":
                if is_ctrl and hasattr(r, "paired_target_r") and math.isfinite(float(r.paired_target_r)) and float(r.paired_target_r) > 0:
                    raw_target = entry_px - float(r.paired_target_r) * risk
                else:
                    span = max(risk, trig_high - float(r.low_4h))
                    raw_target = entry_px - spec.target_retrace * span
                    raw_target = min(raw_target, entry_px - 1.2 * risk)
                    raw_target = max(raw_target, entry_px - 6.0 * risk)
            else:
                raw_target = entry_px - spec.target_r * risk
            if raw_target <= tick * 2.0:
                opp_rows.append({"event_id": eid, "kind": str(r.kind), "status": "unreachable_target"})
                continue
            target_px = _round_down(raw_target, tick, dec)
            if target_px >= entry_px - tick:
                continue
            entry_dict["target_price"] = target_px

        hour_arr = _compute_h1_cloud_dir(sub_ts, sub_c) if spec.exit_kind == "h1_cloud" else np.zeros(len(frame), dtype=np.int8)
        atr_arr = np.full(len(frame), np.nan, dtype=float)
        entries_df = pd.DataFrame([entry_dict])

        try:
            rows_df, _, audit = run_native(
                frame,
                atr_arr,
                hour_arr,
                entries_df,
                policy,
                tick=tick,
                symbol="TKN",
                execution_minutes=5,
                entry_order_mode="limit" if row_use_limit else "market",
            )
        except Exception as exc:
            opp_rows.append({"event_id": eid, "kind": str(r.kind), "status": f"err:{exc}"})
            continue

        if len(rows_df):
            rows_df["event_id"] = eid
            rows_df["kind"] = str(r.kind)
            rows_df["group_id"] = str(r.group_id)
            rows_df["symbol"] = sym
            rows_df["split"] = str(r.split)
            rows_df["year"] = int(r.year)
            rows_df["ts"] = int(r.ts)
            rows_df["btc_4h_bear"] = int(r.btc_4h_bear)
            rows_df["entry_is_maker"] = 1 if row_use_limit else 0
            # Independent slippage stress: count taker legs (entry if market + exit if not resting limit target reason==4)
            exit_is_taker = (rows_df["reason"] != 4).astype(int)
            taker_legs = (0 if row_use_limit else 1) + exit_is_taker
            rows_df["taker_legs"] = taker_legs
            rows_df["risk_pct"] = rows_df["risk"] / rows_df["entry"] * 100.0
            if "target_price" in entry_dict:
                rows_df["planned_target_r"] = (entry_px - entry_dict["target_price"]) / risk
            else:
                rows_df["planned_target_r"] = float("nan")
            rows_df["slip5_net_r"] = rows_df["net_r"] - taker_legs * 0.0005 * rows_df["entry"] / rows_df["risk"]
            rows_df["slip10_net_r"] = rows_df["net_r"] - taker_legs * 0.0010 * rows_df["entry"] / rows_df["risk"]
            rows_df["hold_min"] = (rows_df["exit_i"] - rows_df["entry_i"]) * 5
            out_rows.append(rows_df)
            opp_rows.append({"event_id": eid, "kind": str(r.kind), "status": "filled"})
        else:
            opp_rows.append({"event_id": eid, "kind": str(r.kind), "status": "expired"})

    return {"rows": out_rows, "opps": opp_rows}


def _summarize_side(df: pd.DataFrame) -> dict[str, Any]:
    n = len(df)
    if n == 0:
        return {"n": 0}
    net = df["net_r"].to_numpy(float)
    gross = df["gross_r"].to_numpy(float)
    fee = df["fee_r"].to_numpy(float)
    wins = net > 0
    losses = net < 0
    win_sum = float(net[wins].sum()) if wins.any() else 0.0
    loss_sum = float(-net[losses].sum()) if losses.any() else 0.0
    pf = win_sum / loss_sum if loss_sum > 1e-12 else (99.0 if win_sum > 0 else 0.0)
    avg_win = float(net[wins].mean()) if wins.any() else 0.0
    avg_loss = float(-net[losses].mean()) if losses.any() else 0.0
    payoff = avg_win / avg_loss if avg_loss > 1e-12 else 0.0
    return {
        "n": int(n),
        "win_pct": round(float(wins.mean() * 100.0), 2),
        "payoff_r": round(payoff, 3),
        "mean_gross_r": round(float(gross.mean()), 4),
        "mean_fee_r": round(float(fee.mean()), 4),
        "mean_net_r": round(float(net.mean()), 4),
        "sum_net_r": round(float(net.sum()), 2),
        "pf_r": round(pf, 3),
        "mean_net_bp": round(float(df["net_notional_bp"].mean()), 2),
        "med_risk_pct": round(float(df["risk_pct"].median()), 3),
        "med_hold_h": round(float(df["hold_min"].median() / 60.0), 2),
        "slip5_mean_r": round(float(df["slip5_net_r"].mean()), 4),
        "slip10_mean_r": round(float(df["slip10_net_r"].mean()), 4),
        "tp_pct": round(float((df["reason"] == 4).mean() * 100.0), 2),
        "be_pct": round(float((df["stop_kind"] == 1).mean() * 100.0), 2) if "stop_kind" in df else 0.0,
        "time_exit_pct": round(float((df["reason"] == 0).mean() * 100.0), 2),
    }


def _paired_vs_control(sig: pd.DataFrame, ctl: pd.DataFrame) -> dict[str, Any]:
    if sig.empty or ctl.empty:
        return {"paired_n": 0}
    ctl_by_g = ctl.groupby("group_id")["net_r"].mean()
    m = sig.copy()
    m["ctl_net_r"] = m["group_id"].map(ctl_by_g)
    m = m.dropna(subset=["ctl_net_r"])
    if m.empty:
        return {"paired_n": 0}
    m["diff_r"] = m["net_r"] - m["ctl_net_r"]
    m["day"] = pd.to_datetime(m["ts"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
    day_diff = m.groupby("day")["diff_r"].mean().to_numpy(float)
    n_days = len(day_diff)
    obs = float(m["diff_r"].mean())
    # Day-clustered bootstrap 95% CI & sign-flip p-value
    rng = np.random.default_rng(20261124)
    if n_days >= 5:
        boots = rng.choice(day_diff, size=(4000, n_days), replace=True).mean(axis=1)
        ci_lo, ci_hi = float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))
        signs = rng.choice([-1.0, 1.0], size=(4000, n_days))
        null_means = (signs * day_diff).mean(axis=1)
        p_val = float((np.abs(null_means) >= abs(day_diff.mean())).mean())
    else:
        ci_lo, ci_hi, p_val = float("nan"), float("nan"), float("nan")
    return {
        "paired_n": int(len(m)),
        "days": int(n_days),
        "excess_r": round(obs, 4),
        "day_mean_excess_r": round(float(day_diff.mean()), 4),
        "day_ci95": [round(ci_lo, 4), round(ci_hi, 4)] if math.isfinite(ci_lo) else None,
        "day_sign_flip_p": round(p_val, 4) if math.isfinite(p_val) else None,
    }


def _execute_pool(df_in: pd.DataFrame, spec: ArmSpec, max_workers: int) -> pd.DataFrame:
    if df_in.empty:
        return pd.DataFrame()
    wire_spec = replace(spec, filter_fn=None)
    tasks = [(str(sym), grp.copy(), wire_spec) for sym, grp in df_in.groupby("symbol", sort=True)]
    all_dfs: list[pd.DataFrame] = []
    workers = min(max_workers, len(tasks), os.cpu_count() or 4)
    if workers <= 1:
        for t in tasks:
            r = _run_symbol_group(t)
            all_dfs.extend(r["rows"])
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
            for r in ex.map(_run_symbol_group, tasks, chunksize=max(1, len(tasks) // (workers * 3))):
                all_dfs.extend(r["rows"])
    return pd.concat(all_dfs, ignore_index=True) if all_dfs else pd.DataFrame()


def evaluate_arm(
    catalog: pd.DataFrame,
    spec: ArmSpec,
    *,
    split: str,
    include_controls: bool = True,
    max_workers: int = 8,
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Run NautilusTrader 1.231.0 natively on `split` ('IS' or 'OOS') for `spec`.

    Matched random controls inherit the exact filled risk% and target R of their paired signal
    so excess expectancy isolates signal edge rather than stop-width differences.
    """
    assert split in ("IS", "OOS"), "split must be IS or OOS"
    sub = catalog[catalog["split"] == split]
    sigs = sub[sub["kind"] == "signal"]
    mask = spec.filter_fn(sigs).fillna(False)
    sel_sigs = sigs[mask].copy()
    if sel_sigs.empty:
        return {"arm": spec.name, "split": split, "eligible_signals": 0, "signal": {"n": 0}}, pd.DataFrame()

    sig_df = _execute_pool(sel_sigs, spec, max_workers=max_workers)
    ctl_df = pd.DataFrame()
    if include_controls and len(sig_df):
        risk_map = dict(zip(sig_df["group_id"], sig_df["risk"] / sig_df["entry"]))
        tr_map = dict(zip(sig_df["group_id"], sig_df["planned_target_r"]))
        filled_gids = set(sig_df["group_id"])
        sel_ctls = sub[(sub["kind"] == "control") & (sub["group_id"].isin(filled_gids))].copy()
        sel_ctls["paired_risk_pct"] = sel_ctls["group_id"].map(risk_map)
        sel_ctls["paired_target_r"] = sel_ctls["group_id"].map(tr_map)
        ctl_df = _execute_pool(sel_ctls, spec, max_workers=max_workers)

    res_df = pd.concat([sig_df, ctl_df], ignore_index=True) if len(ctl_df) else sig_df

    elig_n = int(len(sel_sigs))
    filled_sig_n = int(len(sig_df))
    fill_rate = round(filled_sig_n / max(1, elig_n) * 100.0, 2)

    by_year = {}
    if len(sig_df):
        for y, yg in sorted(sig_df.groupby("year")):
            by_year[str(y)] = {
                "n": int(len(yg)),
                "win_pct": round(float((yg["net_r"] > 0).mean() * 100.0), 1),
                "mean_net_r": round(float(yg["net_r"].mean()), 3),
                "sum_net_r": round(float(yg["net_r"].sum()), 2),
            }

    summary = {
        "arm": spec.name,
        "split": split,
        "eligible_signals": elig_n,
        "fill_rate_pct": fill_rate,
        "signal": _summarize_side(sig_df),
        "control": _summarize_side(ctl_df) if include_controls else None,
        "paired_vs_control": _paired_vs_control(sig_df, ctl_df) if include_controls else None,
        "by_year": by_year,
    }
    return summary, res_df

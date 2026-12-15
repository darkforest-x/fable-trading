"""Retrospective R2 support comparison using the Dec 2 immutable Nautilus ledger.

Only completed 5m returns through the entry close define matching volatility.
The original line state is reconstructed from 4H bars with its known/retired
timestamps, and the original Nautilus adapter executes any missing controls.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "experiments/active/exp-m2-r2-support-um632-20261215-v1"
CFG = json.loads((EXP / "config.json").read_text())
SHARED = ROOT / CFG["shared"]
SOURCE = ROOT / CFG["source"]
HOUR = 3_600_000
M5 = 300_000
H4 = 4 * HOUR
CUT = 1_751_328_000_000
END = 1_793_232_000_000
SCEN = "R2_right_rebreak"


@lru_cache(maxsize=1)
def original():
    path = SOURCE.parent / "run_backtest.py"
    spec = importlib.util.spec_from_file_location("radar_original_r2", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def select_signals(ledger):
    """Filter the original population before joining controls by group_id."""
    base = ledger[
        (ledger.scenario == SCEN)
        & (ledger.exit_arm == "tp3r_240h")
        & (ledger.path_mode == "OHLC")
    ]
    signals = base[(base.kind == "signal") & base.btc_4h_green].copy()
    if signals.group_id.duplicated().any():
        raise ValueError("Duplicate signal group")
    return base, signals.sort_values(["symbol", "confirm_close_ms"])


def volatility(close, times):
    """Causal 24h 5m realized volatility, with gaps explicitly unclassified."""
    from yoyo.research_workspace.m1d_body import volatility_bins

    return volatility_bins(close, times, M5, CFG["vol_edges"])


def support_witness(lines, close_ms, resistance, open_ms):
    """Apply the original inclusive retirement boundary to known 4H lines."""
    for line in lines:
        if line["known_ms"] > close_ms:
            continue
        if line["retired_ms"] != -1 and line["retired_ms"] < close_ms:
            continue
        slope = (line["b_price"] - line["a_price"]) / (line["b_ms"] - line["a_ms"])
        level = line["b_price"] + slope * (open_ms - line["b_ms"])
        if slope > 0 and 0 < level < resistance:
            return line
    return None


def valid_candidate(i, signal_i, times, blocks, bins, btc, blocked, taken):
    """Check all matching constraints using values known at the close."""
    t, s = int(times[i]), int(times[signal_i])
    return (
        i != signal_i
        and abs(t - s) <= 720 * HOUR
        and blocks[i] == blocks[signal_i]
        and (t < CUT) == (s < CUT)
        and (t // (6 * HOUR)) % 4 == (s // (6 * HOUR)) % 4
        and bins[signal_i] >= 0
        and bins[i] == bins[signal_i]
        and bool(btc[i])
        and not blocked[i]
        and not taken[i]
    )


def match_indices(
    signals, old_controls, times, blocks, bins, btc, eligible, all_signal_times, seed
):
    """Prefer original executions and draw one control only for unmatched signals.

    The caller supplies index-aligned completed 5m times. Controls cannot
    overlap the signal exclusion or the six-hour selected-control exclusion.
    """
    rng = np.random.default_rng(seed)
    lookup = {int(t): i for i, t in enumerate(times)}
    blocked = np.zeros(len(times), dtype=bool)
    taken = np.zeros(len(times), dtype=bool)
    for t in all_signal_times:
        a, b = np.searchsorted(
            times, [int(t) - 12 * HOUR, int(t) + 12 * HOUR], side="left"
        )
        blocked[a:b] = True
    matches, missing, audit = [], [], []
    # Reserve valid original controls before drawing new ones.
    for s in signals.itertuples(index=False):
        st = int(s.confirm_close_ms)
        si = lookup.get(st)
        found = 0
        if si is not None and bins[si] >= 0:
            candidates = old_controls[old_controls.group_id == s.group_id]
            candidates = candidates.sort_values(["kind", "confirm_close_ms"])
            for c in candidates.itertuples(index=False):
                ci = lookup.get(int(c.confirm_close_ms))
                if (
                    ci is None
                    or not eligible[ci]
                    or not valid_candidate(
                        ci, si, times, blocks, bins, btc, blocked, taken
                    )
                ):
                    continue
                matches.append((s.group_id, ci, c.trade_id))
                a, b = np.searchsorted(
                    times, [times[ci] - 6 * HOUR, times[ci] + 6 * HOUR], side="left"
                )
                taken[a:b] = True
                found += 1
                if found == 2:
                    break
        if not found:
            missing.append((s.group_id, si))
    for gid, si in missing:
        if si is None or bins[si] < 0:
            audit.append((gid, "missing_signal_vol_or_bar"))
            continue
        t = int(times[si])
        lo, hi = np.searchsorted(times, [t - 720 * HOUR, t + 720 * HOUR], side="left")
        ix = np.arange(lo, hi)
        mask = (
            eligible[ix]
            & ~blocked[ix]
            & ~taken[ix]
            & btc[ix]
            & (blocks[ix] == blocks[si])
            & (bins[ix] == bins[si])
            & ((times[ix] < CUT) == (t < CUT))
            & ((times[ix] // (6 * HOUR)) % 4 == (t // (6 * HOUR)) % 4)
        )
        opts = ix[mask]
        if not len(opts):
            audit.append((gid, "no_eligible_control"))
            continue
        ci = int(rng.choice(opts))
        matches.append((gid, ci, None))
        a, b = np.searchsorted(
            times, [times[ci] - 6 * HOUR, times[ci] + 6 * HOUR], side="left"
        )
        taken[a:b] = True
    return matches, audit


def _worker(task):
    (
        sym,
        tick,
        dec,
        base,
        signals,
        btc_times,
        btc_values,
        seed,
        prefix_ids,
        fund_months,
        anchors,
    ) = task
    old = original()
    z5 = np.load(SHARED / "data_5m" / f"{sym}.npz")
    mask = z5["ts"] + M5 <= END
    ts = z5["ts"][mask]
    o, h, l, c = old.lt.snap_ohlc_to_tick(
        z5["open"][mask],
        z5["high"][mask],
        z5["low"][mask],
        z5["close"][mask],
        tick,
        dec,
    )
    times = ts + M5
    blocks = np.r_[0, np.cumsum(np.diff(ts) != M5)]
    eligible = np.r_[np.diff(ts) == M5, False] & (times % HOUR == 0)
    bins = volatility(c, times)
    positions = np.searchsorted(btc_times, (times // H4) * H4)
    valid = positions < len(btc_times)
    safe = np.minimum(positions, len(btc_times) - 1)
    btc = valid & (btc_times[safe] == (times // H4) * H4) & btc_values[safe]
    all_signals = base[base.kind == "signal"].confirm_close_ms.to_numpy()
    controls = base[base.kind.isin(["control_btc_bull", "control_uncond"])]
    matches, missing = match_indices(
        signals, controls, times, blocks, bins, btc, eligible, all_signals, seed
    )
    # Reconstruct the original causal line state and its exact projected level.
    z4 = np.load(SHARED / "data_4h" / f"{sym}.npz")
    m4 = z4["ts"] + H4 <= END
    ts4 = z4["ts"][m4]
    o4, h4, l4, c4 = old.lt.snap_ohlc_to_tick(
        z4["open"][m4], z4["high"][m4], z4["low"][m4], z4["close"][m4], tick, dec
    )
    lines = old._extract_support_lines_4h(ts4, o4, h4, l4, c4)
    witnesses = []
    for s in signals.itertuples(index=False):
        # Original trigger line level is recovered from its resistance anchors.
        a, ap, b, bp = anchors[s.line_id]
        op = int(s.confirm_close_ms) - HOUR
        lv = bp + (bp - ap) / (b - a) * (op - b)
        w = support_witness(lines, int(s.confirm_close_ms), lv, op)
        if bool(w is not None) != bool(s.has_support):
            raise ValueError(f"Support mismatch {s.group_id}")
        if s.group_id in prefix_ids:
            end = int(np.searchsorted(ts4, int(s.confirm_close_ms) - H4, side="right"))
            prefix = old._extract_support_lines_4h(
                ts4[:end], o4[:end], h4[:end], l4[:end], c4[:end]
            )
            if (
                support_witness(prefix, int(s.confirm_close_ms), lv, op) is not None
            ) != bool(s.has_support):
                raise ValueError(f"Prefix mismatch {s.group_id}")
        si = int(np.searchsorted(times, s.confirm_close_ms))
        witnesses.append(
            {
                "group_id": s.group_id,
                "vol_bin": int(bins[si])
                if si < len(times) and times[si] == s.confirm_close_ms
                else -1,
                "support_known_ms": int(w["known_ms"]) if w else None,
                "support_retired_ms": int(w["retired_ms"]) if w else None,
                "prefix_checked": s.group_id in prefix_ids,
            }
        )
    by_gid = signals.set_index("group_id")
    old_by_id = controls.set_index("trade_id")
    rows, native = [], []
    for gid, ci, tid in matches:
        s = by_gid.loc[gid]
        if tid is not None:
            r = old_by_id.loc[tid].to_dict()
            r["trade_id"] = tid
            rows.append(
                {
                    **r,
                    "group_id": gid,
                    "match_origin": "original",
                    "control_vol_bin": int(bins[ci]),
                }
            )
            continue
        px = float(c[ci])
        dist = max(2 * tick, float(s.risk) / float(s.entry) * px)
        stop = old.lt.align_tick(px - dist, tick, dec, "floor")
        risk = px - stop
        if stop <= 0 or risk < 2 * tick * (1 - 1e-7):
            missing.append((gid, "invalid_tick_geometry"))
            continue
        target = old.lt.align_tick(px + 3 * risk, tick, dec, "ceil")
        native.append(
            {
                "trade_id": f"r2ctrl:{gid}",
                "entry_i": ci,
                "block": int(blocks[ci]),
                "side": 1,
                "entry": px,
                "stop": stop,
                "risk": risk,
                "target_price": target,
                "group_id": gid,
                "control_vol_bin": int(bins[ci]),
            }
        )
    if native:
        edf = pd.DataFrame(native)
        out = old._run_nautilus_blocks(
            times,
            o,
            h,
            l,
            c,
            np.zeros(len(times)),
            blocks,
            edf,
            old.STATIC_POLICY_OHLC,
            tick,
            execution_minutes=5,
            max_hold_bars=240 * 12,
        )
        if len(out) != len(edf):
            raise ValueError(f"Native control count mismatch {sym}")
        out = out.merge(
            edf[["trade_id", "group_id", "control_vol_bin"]],
            on="trade_id",
            validate="one_to_one",
        )
        fund_path = SHARED / "funding_index" / f"{sym}.npz"
        if fund_path.exists():
            f = np.load(fund_path)
            ft, fr, fm = f["times"], f["rates"], set(fund_months)
        else:
            ft, fr, fm = np.empty(0, dtype=np.int64), np.empty(0), set()
        for r in out.to_dict("records"):
            cov, cost, n = old.lt.compute_trade_real_funding_bp(
                int(r["entry_ms"]), int(r["exit_ms"]), 1, ft, fr, fm
            )
            rows.append(
                {
                    **r,
                    "symbol": sym,
                    "kind": "control_new",
                    "side": 1,
                    "confirm_close_ms": int(r["entry_ms"]),
                    "funding_covered": cov,
                    "real_funding_cost_bp": cost,
                    "funding_n_events": n,
                    "match_origin": "new",
                }
            )
    return pd.DataFrame(rows), pd.DataFrame(witnesses), missing


def run():
    ledger = pd.read_parquet(SOURCE)
    base, signals = select_signals(ledger)
    manifest = pd.read_csv(SHARED / "universe_manifest.csv").set_index("symbol")
    btc = pd.read_parquet(SHARED / "btc_regime_4h.parquet").dropna(
        subset=["btc_4h_bull"]
    )
    btc_times = btc.confirmed_ms.to_numpy(np.int64)
    btc_values = btc.btc_4h_bull.to_numpy(bool)
    funding = json.loads((SHARED / "funding_coverage.json").read_text())
    lines = pd.read_parquet(SHARED / "v19_lines_all680.parquet")
    # Parent initializes original resistance lookup before fork/spawn tasks.
    # Pass only the needed anchor rows to each worker through a task-local lookup.
    line_map = {
        str(r.line_id): (int(r.a_ms), float(r.a_price), int(r.b_ms), float(r.b_price))
        for r in lines[lines.line_id.isin(signals.line_id)].itertuples(index=False)
    }
    if len(line_map) != signals.line_id.nunique():
        raise ValueError("Missing original resistance anchors")
    ids = signals.iloc[
        np.linspace(0, len(signals) - 1, min(12, len(signals)), dtype=int)
    ].group_id
    prefix_ids = set(ids)
    tasks = []
    for i, (sym, g) in enumerate(signals.groupby("symbol", sort=True)):
        m = manifest.loc[sym]
        bg = base[base.symbol == sym]
        anchors = {lid: line_map[lid] for lid in g.line_id.unique()}
        tasks.append(
            (
                sym,
                float(m.tick),
                int(m.dec),
                bg,
                g,
                btc_times,
                btc_values,
                CFG["seed"] + i,
                prefix_ids,
                funding.get(sym, []),
                anchors,
            )
        )
    with ProcessPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_worker, tasks, chunksize=1))
    controls = pd.concat([r[0] for r in results], ignore_index=True)
    witnesses = pd.concat([r[1] for r in results], ignore_index=True)
    missing = pd.DataFrame(
        [(gid, why) for _, _, miss in results for gid, why in miss],
        columns=["group_id", "reason"],
    )
    pairs, stats = summarize(signals, controls)
    signals.merge(witnesses, on="group_id", validate="one_to_one").to_parquet(
        EXP / "signals.parquet", index=False
    )
    controls.to_parquet(EXP / "controls.parquet", index=False)
    pairs.to_parquet(EXP / "paired.parquet", index=False)
    missing.to_csv(EXP / "unmatched.csv", index=False)
    stats.to_csv(EXP / "statistics.csv", index=False)
    print(
        json.dumps(
            {
                "signals": len(signals),
                "controls": len(controls),
                "matched": int(pairs.group_id.nunique()),
                "unmatched": len(missing),
                "prefix_checks": int(witnesses.prefix_checked.sum()),
            }
        )
    )


def cost_r(frame, slip, funding):
    """Use the original fee-net R and market-only slippage convention."""
    risk_bp = frame.risk.to_numpy(float) / frame.entry.to_numpy(float) * 10000
    drag = slip * (1 + (frame.reason.to_numpy(int) != 4).astype(int))
    if funding:
        drag = drag + frame.real_funding_cost_bp.to_numpy(float)
    return frame.net_r.to_numpy(float) - drag / np.maximum(risk_bp, 1.0)


def weekly_ci(frame, column, draws, seed):
    """Jointly resample UTC weeks, preserving both support groups per draw."""
    day = 86_400_000
    weeks = (frame.confirm_close_ms.to_numpy(np.int64) + 3 * day) // (7 * day)
    unique, inverse = np.unique(weeks, return_inverse=True)
    if len(unique) < 2:
        return (np.nan, np.nan)
    flag = frame.has_support.to_numpy(bool)
    val = frame[column].to_numpy(float)
    sums = [
        np.bincount(inverse[flag == g], weights=val[flag == g], minlength=len(unique))
        for g in (True, False)
    ]
    counts = [
        np.bincount(inverse[flag == g], minlength=len(unique)) for g in (True, False)
    ]
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(draws):
        ix = rng.integers(0, len(unique), len(unique))
        denom = [v[ix].sum() for v in counts]
        if min(denom) > 0:
            diffs.append(sums[0][ix].sum() / denom[0] - sums[1][ix].sum() / denom[1])
    return tuple(np.quantile(diffs, [0.025, 0.975])) if diffs else (np.nan, np.nan)


def summarize(signals, controls):
    """Equal-weight each signal and its own control mean, then contrast groups."""
    out, pair_frames = [], []
    for slip in CFG["slippage_bp"]:
        for funding in (False, True):
            s, c = signals.copy(), controls.copy()
            if funding:
                covered = c.groupby("group_id").funding_covered.all()
                s = s[s.funding_covered & s.group_id.map(covered).fillna(False)]
                c = c[c.group_id.isin(s.group_id)]
            s["signal_r"] = cost_r(s, slip, funding)
            c["control_r"] = cost_r(c, slip, funding)
            cm = c.groupby("group_id").agg(
                control_r=("control_r", "mean"), n_controls=("control_r", "size")
            )
            p = s.merge(cm, on="group_id", how="inner", validate="one_to_one")
            p["excess_r"] = p.signal_r - p.control_r
            p["slip_bp"] = slip
            p["funding"] = funding
            pair_frames.append(
                p[
                    [
                        "group_id",
                        "symbol",
                        "confirm_close_ms",
                        "split",
                        "has_support",
                        "signal_r",
                        "control_r",
                        "excess_r",
                        "n_controls",
                        "slip_bp",
                        "funding",
                    ]
                ]
            )
            for split in ("FULL", "IS", "OOS"):
                q = p if split == "FULL" else p[p.split == split]
                raw = s if split == "FULL" else s[s.split == split]
                if q.empty:
                    continue
                for g in (True, False):
                    sub = q[q.has_support == g]
                    allsub = raw[raw.has_support == g]
                    if sub.empty:
                        continue
                    r = sub.signal_r.to_numpy(float)
                    top = np.sort(r)[-5:].sum()
                    out.append(
                        {
                            "split": split,
                            "slip_bp": slip,
                            "funding": funding,
                            "row": "support" if g else "no_support",
                            "n": len(sub),
                            "n_raw": len(allsub),
                            "n_controls": int(sub.n_controls.sum()),
                            "n_symbols": sub.symbol.nunique(),
                            "signal_r": r.mean(),
                            "control_r": sub.control_r.mean(),
                            "excess_r": sub.excess_r.mean(),
                            "raw_signal_r": allsub.signal_r.mean(),
                            "win_pct": 100 * (r > 0).mean(),
                            "median_r": np.median(r),
                            "top5_net_share": top / r.sum() if r.sum() != 0 else np.nan,
                            "mean_without_top5": np.sort(r)[:-5].mean()
                            if len(r) > 5
                            else np.nan,
                        }
                    )
                a, b = q[q.has_support], q[~q.has_support]
                if a.empty or b.empty:
                    continue
                lo, hi = weekly_ci(q, "signal_r", CFG["bootstrap_draws"], CFG["seed"])
                elo, ehi = weekly_ci(q, "excess_r", CFG["bootstrap_draws"], CFG["seed"])
                out.append(
                    {
                        "split": split,
                        "slip_bp": slip,
                        "funding": funding,
                        "row": "support_minus_no_support",
                        "n": len(q),
                        "n_raw": len(raw),
                        "signal_r": a.signal_r.mean() - b.signal_r.mean(),
                        "control_r": a.control_r.mean() - b.control_r.mean(),
                        "excess_r": a.excess_r.mean() - b.excess_r.mean(),
                        "signal_ci_low": lo,
                        "signal_ci_high": hi,
                        "excess_ci_low": elo,
                        "excess_ci_high": ehi,
                        "n_weeks": (
                            (q.confirm_close_ms + 3 * 86_400_000) // (7 * 86_400_000)
                        ).nunique(),
                    }
                )
    return pd.concat(pair_frames, ignore_index=True), pd.DataFrame(out)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.run:
        run()
    else:
        print("Use --run to execute the registered comparison.")


if __name__ == "__main__":
    main()

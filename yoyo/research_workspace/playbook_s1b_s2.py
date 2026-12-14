"""P0-P2: preserve Dec 6 fills, classify the original sweeps, re-match controls.

No new account, order policy or detector. Production classification is called
only in the app environment. Native execution runs in the Nautilus environment.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_body import sample_indices, volatility_bins

BASE = Path(__file__).resolve().parents[2] / "experiments" / "active"
OUT = BASE / "exp-playbook-v3-s1b-s2-632-20261214-v1"
CFG = json.loads((OUT / "config.json").read_text())
U, V, D = (BASE / name for name in CFG["parents"])
START, CUT, END = CFG["clock_ms"]
H, STEP = 3600000, 300000
KEYS = ["symbol", "side", "confirm_close_ms"]
NAMES = ["m1-tl4h-btcred", "m1-prefvg-b514", "m1-top20-maker"]


def screens(t):
    """Return original order identities, independently of classification or P&L."""
    right = t.entry_arm.eq("R15m_reject_12h")
    limit = t.entry_arm.eq("L1_edge_12h") & t.exit_arm.eq("T3_opp")
    return (
        right
        & t.exit_arm.eq("T1_mid")
        & t.model.eq("M1-D")
        & t.has_4h_tl_confluence
        & ~t.btc_4h_green,
        limit,
        right & t.exit_arm.eq("T3_opp") & t.is_top20_major,
    )


def load_orders():
    t = pd.read_parquet(V / "results_v2_632_5m.parquet")
    p = pd.read_parquet(U / "all_opportunities.parquet")
    p = p[p.entry_arm == "E1_edge"].copy()
    if len(p) != 43388 or p.duplicated(KEYS).any():
        raise ValueError("Unexpected parent cohort")
    groups = [t[m].assign(track=i) for i, m in enumerate(screens(t), 1)]
    if list(map(len, groups)) != [89, 21384, 1392]:
        raise ValueError("Parent flags changed")
    t = pd.concat(groups, ignore_index=True)
    t["card"] = (t.track != 2) | (
        t.has_fvg_pre_sweep & t.causal_week_breadth.between(5, 14)
    )
    if not t.trade_id.is_unique or not np.allclose(t.net_r, t.gross_r - t.fee_r):
        raise ValueError("Duplicate order or unreconciled costs")
    return p, t


def classify_points(p, ts, hi, lo, cl, classify, ema):
    """Classify a fixed sweep using raw NY Monday and only pre-sweep context.

    Monday ends at Tuesday 00:00 NY. V3 uses strict extension penetration,
    pre-sweep visits and EMA at first post-lock 1h, never the confirmation bar.
    """
    bars = [{"high": h, "low": l, "close": c} for h, l, c in zip(hi, lo, cl)]
    e20, e50 = ema(bars)
    for r in p.itertuples():
        lock = r.mon_start + 24 * H
        m, first, sweep = ts.searchsorted([r.mon_start, lock, r.sweep_open_ms])
        if ts[sweep] != r.sweep_open_ms or first > sweep or first - m < 20:
            raise ValueError(f"Missing original sweep {r.sig_key}")
        top, bot = float(max(hi[m:first])), float(min(lo[m:first]))
        long = r.side == 1
        ext = lo[sweep] if long else hi[sweep]
        hit = (
            ext < top - 1.618 * (top - bot) if long else ext > bot + 1.618 * (top - bot)
        )
        kind = classify(
            is_long=long,
            swept_1618=hit,
            sweep_idx=sweep,
            r0=first,
            bars=bars,
            ema20=e20,
            ema50=e50,
            mon_high=top,
            mon_low=bot,
            mid=(top + bot) / 2,
        )
        n = 0
        for k in range(sweep - 1, first - 1, -1):
            if ts[k + 1] - ts[k] != H or (cl[k] >= bot if long else cl[k] <= top):
                break
            n += 1
        yield {
            "sig_key": r.sig_key,
            "v3_kind": kind,
            "prior_outside_closes": n,
            "raw_extreme": ext,
            "swept_1618": hit,
            "monday_bars": first - m,
            "review_outside": not long and not hit and n > 0,
        }


def fvg_end(hi, lo, ts, i, first, side):
    """First completion offset in the original 1h FVG center window [i-6,i]."""
    for k in range(max(2, first, i - 6), i + 1):
        if ts[k + 1] - ts[k - 1] == 2 * H and (
            lo[k + 1] > hi[k - 1] if side < 0 else hi[k + 1] < lo[k - 1]
        ):
            return k + 1 - i
    return None


def breadth(p):
    """Count unique same-side names visible by this confirmation, including ties."""
    first = p.groupby(["week_key", "side", "symbol"]).confirm_close_ms.transform("min")
    if (
        not first.eq(p.confirm_close_ms).all()
        or p.duplicated(["week_key", "side", "symbol"]).any()
    ):
        raise ValueError("E1 must be unique per coin/week/side")
    return (
        p.groupby(["week_key", "side"]).confirm_close_ms.rank(method="max").astype(int)
    )


def build_labels():
    import importlib.util

    from yoyo.monitor.playbook_v3_alerts import _classify_m1_kind, _compute_ema20_50

    spec = importlib.util.spec_from_file_location("shared_tl", D / "lib_trendline.py")
    shared = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shared)
    p, t = load_orders()
    p["mon_start"] = p.week_key.map(
        {
            w: int(pd.Timestamp(w, tz="America/New_York").timestamp() * 1000)
            for w in p.week_key.unique()
        }
    )
    universe = pd.read_csv(D / "universe_manifest.csv").set_index("symbol")
    rows, offsets = [], {}
    for sym, g in p.groupby("symbol"):
        with np.load(D / "data_1h" / f"{sym}.npz") as z:
            ts, op, hi, lo, cl = (z[k] for k in ("ts", "open", "high", "low", "close"))
        rows.extend(
            classify_points(g, ts, hi, lo, cl, _classify_m1_kind, _compute_ema20_50)
        )
        info = universe.loc[sym]
        _, sh, sl, _ = shared.snap_ohlc_to_tick(
            op, hi, lo, cl, info.tick, int(info.dec)
        )
        for r in g.itertuples():
            i = ts.searchsorted(r.sweep_open_ms)
            if ts[i + 1] + H > r.confirm_close_ms:
                raise ValueError("FVG could see beyond MSB")
            offsets[r.sig_key] = fvg_end(
                sh, sl, ts, i, ts.searchsorted(r.mon_start), r.side
            )
    p = p.merge(pd.DataFrame(rows), on="sig_key", validate="1:1")
    p["fvg_end_offset"] = p.sig_key.map(offsets)
    p["breadth_e1"] = breadth(p)
    if not p.fvg_end_offset.notna().eq(p.has_fvg_pre_sweep).all():
        raise ValueError("Original FVG not reproduced")
    cols = [
        "sig_key",
        "v3_kind",
        "mon_start",
        "sweep_open_ms",
        "msb_open_ms",
        "swept_1618",
        "raw_extreme",
        "monday_bars",
        "prior_outside_closes",
        "review_outside",
        "fvg_end_offset",
        "breadth_e1",
        "expires_ms",
        "mid",
        "opp_target",
    ]
    t = t.merge(p[KEYS + cols], on=KEYS, how="left", validate="m:1")
    if t.sig_key.isna().any():
        raise ValueError("Unattached execution")
    with gzip.open(V / "booklet_m1_ledgers.json.gz") as f:
        books = json.load(f)
    r = pd.concat(
        [
            pd.DataFrame(books[name]["rows"])[
                ["event", "entry_ms", "exit_ms", "side", "pnl"]
            ]
            for name in NAMES
        ]
    )
    t = t.merge(
        r.rename(columns={"event": "trade_id", "pnl": "book_pnl"}),
        how="left",
        on=["trade_id", "entry_ms", "exit_ms", "side"],
        validate="1:1",
    )
    if t.book_pnl.notna().sum() != len(r) or not t[t.book_pnl.notna()].card.all():
        raise ValueError("Frozen account mismatch")
    p.to_parquet(OUT / "labels_632.parquet", index=False)
    t.to_parquet(OUT / "orders_632.parquet", index=False)
    print(pd.crosstab(t.track[t.book_pnl.notna()], t.v3_kind))
    print(
        "E1-only vs original breadth differences",
        int((p.breadth_e1 != p.causal_week_breadth).sum()),
    )


def bracket(side, actual, entry, stop, target, tick, dec, align):
    """Scale protective stop and fixed TP at constant relative distances."""
    direction = "floor" if side > 0 else "ceil"
    st = align(entry * (stop / actual), tick, dec, direction)
    tp = align(entry * (target / actual), tick, dec, "ceil" if side > 0 else "floor")
    if min(st, tp, side * (entry - st), side * (tp - entry)) <= 0:
        raise ValueError("Invalid control geometry")
    return st, tp


def control_batch(task):
    """Conditional timing comparison, matching pre-entry 24h RV and time phase."""
    from yoyo.research_workspace.run_m1d_body import bars, lt, v2

    sym, tick, dec, rows, months = task
    dest = OUT / "draws" / (sym + ".parquet")
    if dest.exists():
        return
    ts, prices = bars(sym, "5m", STEP, tick, dec)
    cm, close = ts + STEP, prices[3]
    block = np.r_[0, np.cumsum(np.diff(cm) != STEP)]
    vol = volatility_bins(close, cm, STEP, CFG["vol_edges"])
    blocked = np.zeros(len(cm), bool)
    for r in rows:
        a, b = cm.searchsorted([r["entry_ms"] - 24 * H, r["entry_ms"] + 24 * H + 1])
        blocked[a:b] = True
    orders, meta = [], []
    for r in rows:
        i = int(cm.searchsorted(r["entry_ms"]))
        last = (
            min(
                cm.searchsorted(r["expires_ms"], side="right"),
                block.searchsorted(block[i], side="right"),
            )
            - 1
        )
        if cm[i] != r["entry_ms"] or cm[last] < r["exit_ms"]:
            raise ValueError(r["trade_id"])
        horizon = last - i
        status = "eligible"
        if horizon <= 0:
            status = "empty_horizon"
        elif r["confirm_close_ms"] < CUT <= cm[last]:
            status = "split_boundary"
        elif vol[i] < 0:
            status = "missing_rv"
        key = r["trade_id"]
        seed = CFG["seed"] + int(hashlib.sha256(key.encode()).hexdigest()[:12], 16)
        picks = (
            sample_indices(
                cm,
                block,
                vol,
                blocked,
                i,
                horizon,
                np.random.default_rng(seed),
                window=(START, CUT, END),
            )
            if status == "eligible"
            else []
        )
        meta.append(
            {
                "trade_id": key,
                "draw": 0,
                "ref": key,
                "entry_ms": cm[i],
                "end_ms": cm[last],
                "vol_bin": vol[i],
                "match": status if status != "eligible" or len(picks) else "no_draw",
            }
        )
        for n, j in enumerate(picks, 1):
            px = float(close[j])
            side = r["side"]
            st, tp = bracket(
                side,
                r["entry"],
                px,
                r["stop"],
                r["mid"] if r["track"] == 1 else r["opp_target"],
                tick,
                dec,
                lt.align_tick,
            )
            tag = key + f"/{n}"
            orders.append(
                {
                    "trade_id": tag,
                    "entry_i": j,
                    "end_i": j + horizon,
                    "block": int(block[j]),
                    "entry": px,
                    "stop": st,
                    "target_price": tp,
                    "risk": abs(px - st),
                    "side": side,
                }
            )
            meta.append(
                {
                    "trade_id": tag,
                    "draw": n,
                    "ref": key,
                    "entry_ms": cm[j],
                    "end_ms": cm[j + horizon],
                    "vol_bin": vol[j],
                    "side": side,
                    "stop": st,
                    "target": tp,
                    "maker_eq": r["track"] == 2,
                }
            )
    if orders:
        x = v2._run_nautilus_market_legs(
            cm, *prices, block, pd.DataFrame(orders), v2.STATIC_POLICY_OHLC, tick
        )
        if len(x) != len(orders) or not x.trade_id.is_unique:
            raise ValueError(f"Control count {sym}")
        idx = x.set_index("trade_id").to_dict("index")
        path = D / "funding_index" / (sym + ".npz")
        ft = fr = np.array([])
        if path.exists():
            with np.load(path) as z:
                ft, fr = z["times"], z["rates"]
        for row in meta:
            if not row["draw"]:
                continue
            trade = idx[row["trade_id"]]
            if (
                row["entry_ms"] != trade["entry_ms"]
                or not row["entry_ms"] <= trade["exit_ms"] <= row["end_ms"]
            ):
                raise ValueError(row["trade_id"])
            row.update(
                {
                    k: trade[k]
                    for k in (
                        "entry",
                        "exit_ms",
                        "exit_price",
                        "reason",
                        "ambiguous",
                        "gross_r",
                        "fee_r",
                        "net_r",
                    )
                }
            )
            units = row["entry"] / trade["risk"]
            adj = (v2.TAKER_FEE - v2.MAKER_FEE) * units if row["maker_eq"] else 0.0
            row["matched_net"] = row["net_r"] + adj
            cov, cost, _ = lt.compute_trade_real_funding_bp(
                int(row["entry_ms"]),
                int(row["exit_ms"]),
                row["side"],
                ft,
                fr,
                set(months),
            )
            row["fund_r"] = cost * units / 10000 if cov else np.nan
    tmp = dest.with_suffix(".part")
    pd.DataFrame(meta).assign(symbol=sym).to_parquet(tmp, index=False)
    tmp.replace(dest)


def controls(workers):
    p, t = load_orders()
    data = t[t.track != 3].merge(
        p[KEYS + ["mid", "opp_target", "expires_ms"]], on=KEYS, validate="m:1"
    )
    universe = pd.read_csv(D / "universe_manifest.csv").set_index("symbol")
    months = json.loads((D / "funding_coverage.json").read_text())
    (OUT / "draws").mkdir(exist_ok=True)
    tasks = [
        (
            sym,
            float(universe.at[sym, "tick"]),
            int(universe.at[sym, "dec"]),
            g.to_dict("records"),
            months.get(sym, []),
        )
        for sym, g in data.groupby("symbol")
    ]
    tasks.sort(key=lambda e: -len(e[3]))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(control_batch, t) for t in tasks]
        for n, f in enumerate(as_completed(futures), 1):
            f.result()
            if n % 50 == 0:
                print(n, len(tasks), flush=True)
    df = pd.concat(
        [pd.read_parquet(OUT / "draws" / (e[0] + ".parquet")) for e in tasks],
        ignore_index=True,
    )
    if (
        set(df.loc[df.draw == 0, "ref"]) != set(data.trade_id)
        or not df.trade_id.is_unique
    ):
        raise ValueError("Incomplete native control ledger")
    df.to_parquet(OUT / "matched_632.parquet", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("task", choices=["labels", "controls"])
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.task == "controls":
        controls(args.workers)
    else:
        build_labels()

"""Native 5m execution and matched controls for the paired M1-D experiment.

Reuse the verified V2 T3 ledger for identical orders, never reuse an outcome on
a changed entry or bracket. Control sampling sees the event schedule but never
looks at an exit, realized holding time or return. Trade decisions do not see
the control pool. All remaining fills use the V2 run_native adapter exactly once.
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_body import sample_indices, volatility_bins
from yoyo.research_workspace.run_m1d_body import (
    CACHE, CFG, CUT, END, H, M5, OUT, SHARED, START, atomic_frame, bars,
    check_parity, frozen_trades, lt, run_pool, universe, v2,
)


def execute_symbol(sym, tick, decimals, seed, events, historical, months, cache=CACHE,
                   replay=None, other_entry_times=()):
    """Use an optional exact-order archive for subsequent retest studies."""
    path = cache / f"{sym}.parquet"
    if path.exists():
        return
    t5, prices = bars(sym, "5m", M5, tick, decimals)
    cm = t5 + M5
    block = np.r_[0, np.cumsum(np.diff(cm) != M5)]
    close = prices[3]
    buckets = volatility_bins(close, cm, M5, CFG["vol_edges"])
    blocked = np.zeros(len(cm), dtype=bool)
    for when in [e["entry_ms"] for e in events] + list(other_entry_times):
        a, b = cm.searchsorted([when - 24*H, when + 24*H + 1])
        blocked[a:b] = True
    rng = np.random.default_rng(seed)
    orders, metadata, results = [], {}, {}
    for e in events:
        group = e["pair"]
        i, end = cm.searchsorted([e["entry_ms"], e["end_ms"]])
        if cm[i] != e["entry_ms"] or cm[end] != e["end_ms"] or block[i] != block[end] or end <= i:
            raise ValueError(f"Broken horizon {group}")
        indices = [i, *sample_indices(cm, block, buckets, blocked, i, end-i, rng,
                                       window=(START, CUT, END))]
        for n, j in enumerate(indices):
            entry = float(close[j])
            stop, target = e["stop"], e["opp_target"]
            if n:
                stop = lt.align_tick(entry * (stop/e["entry"]), tick, decimals, "ceil")
                target = lt.align_tick(entry * (target/e["entry"]), tick, decimals, "floor")
            if not 0 < target < entry < stop:
                raise ValueError(f"Invalid bracket {group}")
            key = f"{group}/{n}"
            metadata[key] = dict(symbol=sym, pair=group, draw=n, order_id=key,
                                 entry_ms=int(cm[j]), end_ms=int(cm[j+end-i]), vol_bin=buckets[j],
                                 entry=entry, stop=stop, target=target, risk=stop-entry)
            signature = (int(cm[j]), int(cm[j+end-i]), entry, stop, target)
            if replay is not None and signature in replay:
                results[key] = replay[signature]
            elif n == 0 and e["uses_parent"]:
                old = historical[e["week_key"]]
                if (old["entry_ms"], old["stop"], old["entry"]) != (cm[j], stop, entry):
                    raise ValueError(f"Cache mismatch {key}")
                results[key] = old
            else:
                orders.append(dict(trade_id=key, entry_i=j, end_i=j+end-i, side=-1,
                                   entry=entry, stop=stop, target_price=target,
                                   risk=stop-entry, block=int(block[j])))
    if orders:
        ledger = v2._run_nautilus_market_legs(
            cm, *prices, block, pd.DataFrame(orders), v2.STATIC_POLICY_OHLC, tick)
        if len(ledger) != len(orders) or not ledger.trade_id.is_unique:
            raise ValueError(f"Native order reconciliation failed for {sym}")
        results.update(ledger.set_index("trade_id").to_dict("index"))

    fund_path = SHARED / "funding_index" / f"{sym}.npz"
    ft = fr = np.array([])
    if fund_path.exists():
        with np.load(fund_path) as z:
            ft, fr = z["times"], z["rates"]
    for key, row in metadata.items():
        r = results[key]
        if r["entry_ms"] != row["entry_ms"] or not row["entry_ms"] <= r["exit_ms"] <= row["end_ms"]:
            raise ValueError(f"Noncausal fill {key}")
        row.update({k: r[k] for k in ("exit_ms", "exit_price", "reason", "ambiguous",
                                      "gross_r", "fee_r", "net_r", "peak_r")})
        cov, cost, _ = lt.compute_trade_real_funding_bp(
            row["entry_ms"], int(row["exit_ms"]), -1, ft, fr, set(months))
        row["funding_covered"] = cov
        row["fund_r"] = cost * row["entry"] / 10000 / row["risk"] if cov else np.nan
        row["slip10_r"] = .001 * (1 + int(row["reason"] != 4)) * row["entry"] / row["risk"]
        row["native_source"] = r.get("archive", "V2" if "exit_arm" in r else "current")
    atomic_frame(pd.DataFrame(list(metadata.values())), path)


def execute(workers):
    frame = pd.read_parquet(OUT / "structures_632.parquet")
    check_parity(frame)
    trades = frame[frame.status == "fill"].sort_values(["symbol", "week_key", "mode"]).copy()
    dims = ["symbol", "week_key", "entry_ms", "end_ms", "entry", "stop", "opp_target"]
    trades["pair"] = trades.groupby(dims, sort=True).ngroup().map("m{}".format)
    parent_ids = set(trades.loc[trades["mode"] == "original", "pair"])
    trades["uses_parent"] = trades.pair.isin(parent_ids)
    unique = trades.drop_duplicates("pair")
    indexed = {s: g.to_dict("records") for s, g in unique.groupby("symbol")}
    old = {s: g.set_index("week_key").to_dict("index")
           for s, g in frozen_trades().groupby("symbol")}
    months = json.loads((SHARED / "funding_coverage.json").read_text())
    CACHE.mkdir(exist_ok=True)
    jobs = [(r.symbol, r.tick, r.dec, CFG["seed"]+i, indexed[r.symbol],
             old.get(r.symbol, {}), months.get(r.symbol, []))
            for i, r in enumerate(universe().itertuples()) if r.symbol in indexed]
    print(f"{len(unique)} distinct entries. Reuse {len(parent_ids)} native fills.", flush=True)
    for _ in run_pool(execute_symbol, jobs, workers):
        pass
    all_legs = pd.concat([pd.read_parquet(CACHE / f"{s}.parquet") for s in indexed], ignore_index=True)
    actual = all_legs[all_legs.draw == 0]
    if not actual.pair.is_unique or set(actual.pair) != set(unique.pair):
        raise ValueError("Native result count mismatch")
    links = ["symbol", "pair", "entry_ms", "end_ms", "entry", "stop", "risk"]
    fills = trades.merge(actual, on=links, how="inner", validate="many_to_one")
    if len(fills) != len(trades) or not (fills.target == fills.opp_target).all():
        raise ValueError("Trade or target mismatch")
    atomic_frame(fills, OUT / "fills_632.parquet")
    atomic_frame(all_legs[all_legs.draw > 0], OUT / "controls_632.parquet")
    print(f"{len(fills)} arm rows, {len(all_legs)-len(unique)} control fills", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    execute(parser.parse_args().workers)

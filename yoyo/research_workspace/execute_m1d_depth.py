"""Replay distinct strict M1-D orders once. Reuse identical native V2/body fills.

The V2 ledger omits expiry and target. Recover them only from its original
event on a verified symbol/week/confirmation/stop match. All archive matches
require the same symbol, short market entry time, price, horizon and bracket.
Draw controls against the union of the three new entry schedules.
"""
from __future__ import annotations

import json

import pandas as pd

from yoyo.research_workspace.execute_m1d_body import execute_symbol
from yoyo.research_workspace.m1d_depth import CFG, KEY, ORDER, OUT, SHARED, archived
from yoyo.research_workspace.run_m1d_body import (
    SHARED as PRICE_ROOT, atomic_frame, run_pool, universe, v2,
)

SIGNATURE = ["entry_ms", "end_ms", "entry", "stop", "target"]
OUTCOMES = ["exit_ms","exit_price","reason","ambiguous","gross_r","fee_r","net_r","peak_r"]


def native_archive():
    raw = pd.read_parquet(v2.HERE/"results_v2_632_5m.parquet")
    old = raw[(raw.model == "M1-D") & (raw.exit_arm == "T3_opp") & raw.entry_arm.isin(
        ["R5m_reject_12h", "R15m_reject_12h", "R15m_deep_reject_12h"])]
    if not (old.entry_taker_frac == 1).all():
        raise ValueError("Expected market entries")
    s = archived("structures")
    event = s[(s["mode"] == "original") & s.eligible]
    fields = KEY + ["confirm_close_ms","stop"]
    known = old.merge(event[fields + ["end_ms","opp_target"]], on=fields,
                      validate="many_to_one", how="left")
    if known.end_ms.isna().any() or (known.exit_ms > known.end_ms).any():
        raise ValueError("V2 event mismatch")
    known = known.rename(columns={"opp_target": "target"})
    columns = ["symbol"] + SIGNATURE + OUTCOMES
    ledger = pd.concat([archived("fills")[columns].assign(archive="body"),
                        known[columns].assign(archive="V2"),
                        archived("controls")[columns].assign(archive="body-control")],
                       ignore_index=True)
    index = ["symbol"] + SIGNATURE
    grouped = ledger.groupby(index, sort=False)
    if (grouped[OUTCOMES].nunique(dropna=False) > 1).any().any():
        raise ValueError("Conflicting outcomes for identical historical orders")
    return ledger.drop_duplicates(index)


def run(workers=6):
    if PRICE_ROOT != SHARED:
        raise ValueError("Price pool mismatch")
    s = pd.read_parquet(OUT/"signals_632.parquet")
    f = s[s.status == "fill"].sort_values(KEY+["depth"]).copy()
    f["pair"] = f.groupby(ORDER, sort=True).ngroup().map("depth{}".format)
    f["uses_parent"] = False
    unique = f.drop_duplicates("pair")
    indexed = {sym:g.to_dict("records") for sym,g in unique.groupby("symbol")}
    known = native_archive()
    history = {sym:g.set_index(SIGNATURE, drop=False)[OUTCOMES+["entry_ms", "archive"]].to_dict("index")
               for sym,g in known.groupby("symbol")}
    for records in history.values():
        for (start, end, *_), record in records.items():
            if start != record["entry_ms"] or not start <= record["exit_ms"] <= end:
                raise ValueError("Archive lost its entry clock")
    months = json.loads((SHARED/"funding_coverage.json").read_text())
    cache = OUT/"batches"
    cache.mkdir(exist_ok=True)
    jobs = [(r.symbol, r.tick, r.dec, CFG["seed"]+i, indexed[r.symbol], {},
             months.get(r.symbol, []), cache, history.get(r.symbol, {}))
            for i,r in enumerate(universe().itertuples()) if r.symbol in indexed]
    print(f"{len(unique)} orders across {len(indexed)} symbols, {len(known)} archived", flush=True)
    for _ in run_pool(execute_symbol, jobs, workers):
        pass
    ledger = pd.concat([pd.read_parquet(cache/f"{sym}.parquet") for sym in indexed], ignore_index=True)
    if ledger.order_id.duplicated().any():
        raise ValueError("Duplicate native order")
    actual, controls = ledger[ledger.draw == 0], ledger[ledger.draw > 0]
    if not actual.pair.is_unique or set(actual.pair) != set(unique.pair):
        raise ValueError("Native order set drift")
    links = ["symbol","pair","entry_ms","end_ms","entry","stop","risk"]
    fills = f.drop(columns="uses_parent").merge(actual, on=links, validate="many_to_one")
    if len(fills) != len(f) or not (fills.target == fills.opp_target).all():
        raise ValueError("Execution link drift")
    baseline = archived("fills")
    left = fills[fills.depth == 30].set_index(KEY)
    right = baseline[baseline["mode"] == "strict"].set_index(KEY)
    pd.testing.assert_frame_equal(left[SIGNATURE+OUTCOMES].sort_index(),
                                  right[SIGNATURE+OUTCOMES].sort_index(),
                                  check_dtype=False, check_exact=True)
    atomic_frame(fills, OUT/"fills_632.parquet")
    atomic_frame(controls, OUT/"controls_632.parquet")
    print("Reconciled:", actual.native_source.value_counts().to_dict(), len(controls),
          "controls,", len(set(actual.pair)-set(controls.pair)), "unmatched")


def tick_audit():
    """Reuse all identical orders and controls. Execute only previously unseen entries."""
    s = pd.read_parquet(OUT/"ticks_signals_632.parquet")
    old = pd.read_parquet(OUT/"fills_632.parquet")
    controls = pd.read_parquet(OUT/"controls_632.parquet")
    groups = old.drop_duplicates("pair")
    new = s[s.status == "fill"].merge(groups[ORDER+["pair"]], how="left", on=ORDER,
                                     validate="many_to_one")
    fresh = new[new.pair.isna()].drop_duplicates(ORDER).copy()
    fresh["pair"] = [f"tick{i}" for i in range(len(fresh))]
    fresh["uses_parent"] = False
    native = ["symbol","pair"] + SIGNATURE + OUTCOMES + [
        "risk","vol_bin","order_id","draw","funding_covered","fund_r","slip10_r","native_source"]
    pieces = [groups[native], controls[native]]
    if len(fresh):
        meta = universe().set_index("symbol")
        months = json.loads((SHARED/"funding_coverage.json").read_text())
        cache = OUT/"batches"/"tick_audit"
        cache.mkdir(exist_ok=True)
        for sym, g in fresh.groupby("symbol"):
            execute_symbol(sym, float(meta.at[sym,"tick"]), int(meta.at[sym,"dec"]),
                           CFG["seed"]+len(meta)+meta.index.get_loc(sym), g.to_dict("records"),
                           {}, months.get(sym, []), cache, None, new.loc[new.symbol==sym,"entry_ms"])
            pieces.append(pd.read_parquet(cache/f"{sym}.parquet")[native])
    ledger = pd.concat(pieces, ignore_index=True)
    links = ["symbol","entry_ms","end_ms","entry","stop","risk","target"]
    new["target"] = new.opp_target
    fills = new.drop(columns="pair").merge(ledger[ledger.draw==0], on=links, validate="many_to_one")
    if len(fills) != len(new):
        raise ValueError("Missing tick-audit execution")
    refs = ledger[(ledger.draw>0) & ledger.pair.isin(fills.pair)]
    atomic_frame(fills, OUT/"ticks_fills_632.parquet")
    atomic_frame(refs, OUT/"ticks_controls_632.parquet")
    print(f"Tick audit: {len(fresh)} new native orders, {len(fills)} arm fills")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exact-ticks", action="store_true")
    if parser.parse_args().exact_ticks:
        tick_audit()
    else:
        run()

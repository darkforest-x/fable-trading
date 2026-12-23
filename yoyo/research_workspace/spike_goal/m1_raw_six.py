"""Remove only the optimized admission policy from the pinned six-phase M1 study.

Reuse desktop events, their pre-signal state, funding prints and existing native
receipts. Settle the incremental signals and their matched clocks in Nautilus.
Allocate the resulting union from scratch, never append PnL to the old book.
"""

from __future__ import annotations

import gzip
import io
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import m1_six as base
from . import mac_half_follow

si = base.si
ROOT = si.ROOT.parent / "exp-spike-m1-raw-six-okx2-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1_raw_six"
scoped = mac_half_follow.scoped


def parent():
    config = json.loads((ROOT / "config.json").read_text())
    previous = si.config()
    assert config["entries"] == dict.fromkeys("ABCD", "original")
    for key in (
        "symbols",
        "dates",
        "plan",
        "regime",
        "funding_protocol",
        "account",
        "risk",
        "controls",
        "seed",
        "costs",
        "production_eligible",
        "training_eligible",
    ):
        assert previous[key] == config[key], key
    path = si.ROOT / "summary.json"
    assert config["parents"] == {si.ROOT.name: base.o.sha(path)}
    summary = json.loads(path.read_text())
    for name, digest in summary["files"].items():
        assert base.o.sha(si.ROOT / name) == digest
    for name, digest in summary["sources"].items():
        assert base.o.sha(Path(__file__).with_name(name)) == digest
    return config, summary


def read(name):
    return json.loads(
        gzip.decompress((si.ROOT / ("okx2-" + name + ".json.gz")).read_bytes())
    )


def admit(doc):
    """All first executable events pass. Keep old gate decisions for attribution only."""
    seen = set()
    rows = []
    for r in doc["rows"]:
        assert r["event"] not in seen and r["model"] in {"M1-" + m for m in "ABCD"}
        seen.add(r["event"])
        assert r["entry_time"] == r["t"] + base.o.FIVE
        assert r["stage"] == doc["states"][r["symbol"]][str(r["t"] // si.DAY * si.DAY)]
        rows.append(
            dict(
                r,
                previous_gate=r["gate"],
                previous_admitted=r["admitted"],
                gate="original",
                admitted=True,
            )
        )
    return dict(doc, rows=rows)


def candles(doc):
    """Recover the identical 5m grid using the parent month sources in memory."""
    client, archive = si.d.audit.base.History(), si.d.audit.base.History()
    months = list(si.mk.h.funding.months(si.LEFT, si.END))

    def month(symbol, m):
        lo, hi = si.mk.boundary(m)
        a, b = max(lo, si.LEFT), min(hi, si.END)
        meta = doc["meta"][symbol]
        if m in meta["native_months"]:
            arr = si.native_month(client, symbol, a, b)
        else:
            arr, _, sha, disputed = si.d.zip_five(archive, symbol, m)
            assert sha == meta["minute_zips"][m]
            arr = arr.copy()
            for t in disputed:
                bar = si.native_month(client, symbol, int(t), int(t) + si.o.FIVE)
                assert len(bar) == 1 and bar[0, 0] == t
                arr[np.searchsorted(arr[:, 0], t)] = bar[0]
        si.d.data.check(arr, a, b, si.o.FIVE)
        return arr

    data = {}
    with ThreadPoolExecutor(5) as api, ThreadPoolExecutor(5) as bulk:
        tasks = {
            (s, m): (api if m in doc["meta"][s]["native_months"] else bulk).submit(
                month, s, m
            )
            for s in si.CORE
            for m in months
        }
        for s in si.CORE:
            parts = []
            for m in months:
                work = tasks[s, m]
                if work.exception():
                    print(s, m, repr(work.exception()), flush=True)
                    work = api.submit(month, s, m)
                parts.append(work.result())
            bars = np.vstack(parts)
            si.d.data.check(bars, si.LEFT, si.END, si.o.FIVE)
            assert [len(bars), si.f.digest(bars)] == doc["meta"][s]["5m"]
            data[s, "5m"] = (bars,)
    return data


def join_orders(rows, saved, added, grid, arrays):
    """Keep existing random clocks and actual orders, including the exact horizon."""
    prior = {v["event"]: v for v in rows if v["previous_admitted"]}
    assert set(prior) == {p["event"] for p in saved if not p["draw"]}
    assert {t["event"] for t in added if not t["draw"]} == {
        r["event"] for r in rows if not r["previous_admitted"]
    }
    orders = list(added)
    for p in saved:
        r = prior[p["event"]]
        assert p["time"] == grid[p["i"]]
        assert p["price"] == arrays[p["symbol"]][p["i"], 3]
        if not p["draw"]:
            assert (p["time"], p["price"], grid[p["end_i"]]) == (
                r["entry_time"],
                r["entry"],
                r["expires"],
            )
        orders.append(
            {k: v for k, v in p.items() if k not in ("net_r", "legs", "last")}
        )
    assert len(orders) == len({(p["event"], p["draw"]) for p in orders})
    return sorted(orders, key=lambda t: (t["i"], -t["score"], t["event"], t["draw"]))


def evaluate(payload):
    _, summary = parent()
    assert si.b.engines() == summary["engine"]
    old = read("execution")
    saved = old["receipts"][base.BASE]
    assert not old["alternative"]
    ids = {t["event"] for t in saved}

    def candidates(rows, grid, arrays, start, cfg):
        new = [v for v in rows if not v["previous_admitted"]]
        incremental = base.locked_candidates(new, grid, arrays, start, cfg)
        return join_orders(rows, saved, incremental, grid, arrays)

    def receipts(orders, grid, arrays, terms):
        incremental = [p for p in orders if p["event"] not in ids]
        main, alt = base.receipts(incremental, grid, arrays, terms)
        for p in saved:
            key = (p["event"], p["draw"])
            assert key not in main
            assert all(not leg["funding"] for leg in p["legs"])
            main[key] = p["legs"]
        assert len(main) == len(orders)
        return main, alt

    result = scoped(base.evaluate, locked_candidates=candidates, receipts=receipts)(
        payload
    )
    assert result["start"] == summary["charged_from"]
    for kind, prior in old["receipts"].items():
        current = {(t["event"], t["draw"]): t for t in result["receipts"][kind]}
        assert all(current[p["event"], p["draw"]] == p for p in prior)
    return result


def comparison(result):
    """Pair the two ledger paths by scope, model and stage with their own sizes."""
    old = pd.read_csv(si.ROOT / "okx2-groups.csv", encoding="utf-8-sig")
    keys = ["path", "account", "model", "stage"]
    new = pd.DataFrame(result["metrics"])
    merged = old.merge(
        new, on=keys, validate="one_to_one", suffixes=("_filtered", "_raw")
    )
    assert len(old) == len(merged) == len(new)
    merged["delta_trades"] = merged["trades_raw"] - merged["trades_filtered"]
    merged["delta_pnl"] = merged["net_raw"] - merged["net_filtered"]
    return merged


def run(data):
    cfg, parent_meta = parent()
    doc = admit(read("signal-audit"))
    for s in si.CORE:
        bars = data[s, "5m"][0]
        assert [len(bars), si.f.digest(bars)] == doc["meta"][s]["5m"]
    assert not (ROOT / "summary.json").exists()
    result = scoped(base.settle, MODULE=MODULE)((data,), doc)
    doc["alignment"] = {
        "parent_events": len(doc["rows"]),
        "retained": sum(v["previous_admitted"] for v in doc["rows"]),
        "reused_receipts": {
            k: len(v) for k, v in read("execution")["receipts"].items()
        },
    }
    scoped(base.export, ROOT=ROOT)(doc, result)
    table = ROOT / "okx2-comparison.csv"
    comparison(result).to_csv(
        table, index=False, encoding="utf-8-sig", float_format="%.10g"
    )
    path = ROOT / "summary.json"
    meta = json.loads(path.read_text())
    meta["parents"] = cfg["parents"]
    meta["files"][table.name] = base.o.sha(table)
    assert meta["engine"] == parent_meta["engine"]
    for f in (Path(__file__), Path(mac_half_follow.__file__)):
        meta["sources"][f.name] = base.o.sha(f)
    path.write_text(json.dumps(meta, indent=2, allow_nan=False) + "\n")
    return meta


def main():
    parent()
    if (ROOT / "summary.json").exists():
        meta = json.loads((ROOT / "summary.json").read_text())
        assert all(
            base.o.sha(ROOT / name) == digest for name, digest in meta["files"].items()
        )
        assert all(
            base.o.sha(Path(__file__).with_name(name)) == digest
            for name, digest in meta["sources"].items()
        )
    else:
        meta = run(candles(read("signal-audit")))
    print(meta["overall"])


if __name__ == "__main__":
    if sys.argv[1:] == ["evaluate"]:
        raw = np.load(io.BytesIO(sys.stdin.buffer.read()), allow_pickle=False)
        sys.stdout.buffer.write(base.c.pack(evaluate(raw)))
    else:
        main()

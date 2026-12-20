"""Measure dependence on each single booked entry using archived native Mac fills.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_single_miss <directory>
Omit one parent before allocation. No receipt, rule, cost or budget changes.
The ex-post fragility set must never be used for choosing actual entries.
"""
from collections import Counter
import gzip
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_btc_direction as btc
from . import mac_v6_tiers as tiers
from . import mac_v6_volume_floor as volume

m, week, h = btc.m, btc.week, btc.h
MOD = "yoyo.research_workspace.spike_goal.mac_v6_single_miss"
VOL = m.p.ROOT/"exp-spike-mac-v6-volume-floor-okx26-20261220-v1"/"okx26-mac-v6-volume-floor.json.gz"
HASH = "33a2657c37fc08d9f9851c3dac66ed240920df9f0a2903c59572f6229baf70fa"
NAME = "recent"


def critical(base, omitted, stress=False):
    """A miss can break only a previously satisfied strict target."""
    def passed(row):
        return not row["insolvent"] and week.qualified(row, stress=stress)

    return passed(base) and not passed(omitted)


def split_effect(base, changed, event):
    """Retain signs of original contributions and reconcile all four terms."""
    left, right = [{o["event"]: o for o in row["orders"]} for row in (base, changed)]
    assert len(left) == len(base["orders"]) and len(right) == len(changed["orders"])
    assert event not in right
    if event not in left:
        assert left == right and base["end"] == changed["end"]
    diff = week.influence(base, changed, {event})
    delta = diff["added_net"] + diff["common_change"] - diff["direct_net"] - diff["displaced_net"]
    assert isclose(delta, changed["end"] - base["end"], abs_tol=1.e-6)
    return diff


def check_before(rows, base, changed, event, nav, original_nav):
    """Earlier same-quote applications remain ahead, including earlier entrants at the same instant."""
    index = {r["event"]: i for i, r in enumerate(rows)}
    pos = index[event]
    assert len(index) == len(rows) and rows[pos]["payer"]
    i = rows[pos]["i"]
    np.testing.assert_array_equal(nav[:i], original_nav[:i])
    previous = [[o for o in row["orders"] if index[o["event"]] < pos] for row in (base, changed)]
    assert previous[0] == previous[1]
    return len(previous[0])


def compare(folder, key, ids, rows, tape, grid, bars, reference):
    """Verify every account through the original allocator and isolated VectorBT."""
    import pandas as pd
    import vectorbt as vbt

    legs = {r["event"]: r for r in rows}
    assert len(legs) == len(rows) and len(ids) == len(set(ids))
    fraction, cfg = key.split("@")
    base_nav, orders, base = week.account(rows, tape, grid, key, legs, bars)
    week.check_full(base, reference, reference["orders"])
    base["audit"] = m.audit(rows, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction)
    paid = {o["event"] for o in orders}
    cases, curves, metrics = {}, {"base": base_nav}, {"base": base}
    for k in ids:
        if k not in legs:
            cases[k] = dict(state="absent")
            continue
        kept = [r for r in rows if r["event"] != k]
        nav, orders, row = week.account(kept, tape, grid, key, legs, bars)
        assert not row["insolvent"]
        row["prior_fills"] = check_before(rows, base, row, k, nav, base_nav)
        if k in paid:
            row["audit"] = m.audit(kept, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction)
        else:
            # Contrary to a virtual reservation, an unfunded payer did not take a seat.
            np.testing.assert_array_equal(nav, base_nav)
            assert row["orders"] == base["orders"]
        row.update(state="funded" if k in paid else "unfunded",
                   lost=critical(base, row), stress_lost=critical(base, row, True),
                   influence=split_effect(base, row, k), path_sha=sha256(m.c.pack(row["orders"])).hexdigest())
        del row["orders"]
        cases[k], curves[k], metrics[k] = row, nav, row

    frame = pd.DataFrame(curves)
    ret = frame.vbt.to_returns().vbt.returns(freq="5min")
    np.testing.assert_allclose(ret.total()+1, [a["end"]/m.c.CAPITAL for a in metrics.values()], rtol=1.e-9, atol=1.e-10)
    np.testing.assert_allclose(-ret.max_drawdown(), [a["max_dd"] for a in metrics.values()], rtol=0., atol=1.e-8)
    return dict(base=base, cases=cases, states=dict(Counter(c["state"] for c in cases.values())))


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    refs = json.loads(gzip.decompress((folder/"refs.gz").read_bytes()))
    tables = json.loads(gzip.decompress((folder/f"{NAME}.gz").read_bytes()))
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == refs["runtime"]
    with np.load(folder/f"{NAME}-stress.npz", allow_pickle=False) as data:
        bars = dict(data)
    accounts = {}
    with np.load(folder/f"{NAME}.npz", allow_pickle=False) as data:
        for label in h.CLOCKS:
            tape, grid = data[label], data["grid"]
            group = accounts[label] = {}
            for key, reference in refs["accounts"][label].items():
                group[key] = compare(folder, key, refs["ids"], tables[label], tape, grid, bars, reference)
                print(label, key, group[key]["states"], flush=True)
    (folder/"accounts.gz").write_bytes(m.c.pack(accounts))


def constraints(raw, key, orders):
    """Link the funding ledger with the archived entry bar, including both exits if present."""
    source = raw["accounts"]["all"][key]
    records, result = raw["records"]["all"], {}
    index = {o["event"]: o for o in orders}
    for row in source["rows"]:
        for k, part, units, price in row["parts"]:
            if part != -1:
                continue
            rec = records[k]
            assert k not in result and row["j"] == index[k]["i"]+1 == rec["i"]+1
            assert row["symbol"] == rec["symbol"] and price == rec["entry"] and units == index[k]["units"]
            bar = raw["prices"][row["symbol"]][str(row["j"])]
            assert bar["start"] == rec["after"]["time"] and bar["vol"] > 0
            assert isclose(row["quantity"]/bar["vol"], row["minimum"])
            result[k] = dict(quote=rec["after"], entry=units*price, volume=bar["vol"], quantity=units,
                             bar_notional=row["notional"], joint=row["exit"], required_per_unit=row["minimum"])
    assert result.keys() == index.keys() and len(index) == source["trades"]
    return result


def reconcile(accounts, keys, ids, raw):
    """Compare only same-ID omissions. Absent matches never inherit a zero effect."""
    out = {}
    for key in keys:
        clocks = {label: accounts[label][key] for label in h.CLOCKS}
        primary = clocks["all"]
        assert primary["states"] == {"funded": len(ids)}
        primary["execution"] = constraints(raw, key, primary["base"]["orders"])
        summary = out[key] = dict(base_tiers=tiers.grade({l: c["base"] for l, c in clocks.items()}),
                                  lost=[], stress_lost=[], unpaired=[])
        for k in ids:
            batch = {label: c["cases"][k] for label, c in clocks.items()}
            row = batch["all"]
            for field in ("lost", "stress_lost"):
                if row[field]:
                    summary[field].append(k)
            unavailable = {l for l, c in batch.items() if c["state"] == "absent"}
            if unavailable:
                assert unavailable == {"matched", "random1", "random2"}
                summary["unpaired"].append(k)
            else:
                row["tiers"] = tiers.grade(batch)
    return out


def main(root):
    target = root/"okx26-mac-v6-single-miss.json.gz"
    if target.exists():
        raise FileExistsError(target)
    inputs = [(VOL, HASH), (volume.prior.SECOND_FILE, volume.prior.SECOND_SHA),
              (volume.edge.receipts.SOURCE, volume.edge.receipts.SHA),
              (btc.past.warm.past.SOURCE, btc.past.warm.past.SHA), (m.policy.weeks.SOURCE, m.policy.weeks.SHA)]
    history, old, v5, coverage, daily = [m.p.archive(*pair) for pair in inputs]
    result, start = m.policy.weeks.watch.prior.baseline()
    for ref in (history, old, v5, coverage, daily):
        assert all(result[k] == ref[k] for k in ("risk", "costs", "versions"))
    assert history["windows"][NAME] == old["windows"][NAME] == v5["windows"][NAME] == coverage["windows"][NAME]
    assert history["locked"] == old["locked"] and history["keys"] == [volume.edge.V5, old["locked"], *old["hindsight"]]
    assert old["runtime"] == v5["runtime"]
    assert old["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(history["sources"])
    for path in map(Path, [__file__, volume.__file__, btc.__file__, btc.joint.__file__, btc.past.__file__,
                           tiers.__file__, m.__file__, m.src.__file__, m.RULE, week.__file__,
                           week.prior.__file__, week.cover.__file__, m.c.__file__, m.policy.weeks.__file__]):
        assert sources.setdefault(path.name, m.o.sha(path)) == m.o.sha(path)
    keys = history["keys"]
    refs = {l: {volume.edge.V5: v5["periods"][NAME][l][volume.edge.V5]["base"],
                **{k: old["periods"][NAME][l]["accounts"][k]["base"] for k in keys[1:]}} for l in h.CLOCKS}
    ids = [o["event"] for o in refs["all"][old["locked"]]["orders"]]
    assert len(ids) == len(set(ids)) == 122
    assert all([o["event"] for o in a["orders"]] == ids for a in refs["all"].values())
    assert set(old["hindsight"]) == {k for k, a in refs["all"].items() if week.qualified(a)}
    result.update(name=NAME, window=history["windows"][NAME], sources=sources, ids=ids, keys=keys,
                  inputs=list(dict.fromkeys([*history["inputs"], *(v for _, v in inputs)])),
                  **{k: old[k] for k in ("locked", "hindsight", "runtime", "swift_version", "target", "max_dd")})
    raw, _, broad, market, grid = start(NAME)
    book = m.policy.weeks.recover(raw, broad, daily["periods"][NAME]["added"])
    assert [grid[288], grid[-1]] == result["window"]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        records = coverage["periods"][NAME]["records"]
        result["selection"] = btc.joint.prepare(folder, NAME, book, market, grid, records, history["stress_bars"][NAME])
        (folder/"refs.gz").write_bytes(m.c.pack(dict(ids=ids, accounts=refs, runtime=old["runtime"])))
        subprocess.run([m.src.VBT, "-m", MOD, "--vectorbt", folder], check=True)
        result["accounts"] = json.loads(gzip.decompress((folder/"accounts.gz").read_bytes()))
    result["summary"] = reconcile(result["accounts"], keys, ids, history["periods"][NAME])
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    (evaluate if sys.argv[1] == "--vectorbt" else main)(Path(sys.argv[-1]))

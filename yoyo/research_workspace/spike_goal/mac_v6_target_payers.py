"""Apply the archived two-limit cover check only to original paying candidates.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_target_payers <directory>
Unpaid candidates can only reserve seats, never receive money. Use the exact
same native receipts, quote decisions, account sizing and release schedule.
"""
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_target_cover as test

m, h, shared = test.m, test.history, test.shared
SOURCE = m.p.ROOT/"exp-spike-mac-v6-target-cover-okx26-20261220-v1"/"okx26-mac-v6-target-cover.json.gz"
SHA = "b62e67185558e71258fbeb9dadcf310e09538ab7493c07f73e7bd7761fd0e272"


def retained(proof, paid):
    """Use only the archived per-quote decision and original payer label."""
    assert paid <= proof.keys()
    return {k for k, q in proof.items() if k not in paid or q["keep"]}


def occupancy(rows, account):
    """Audit already-funded IDs against reservations. Never allocate cash or compute returns."""
    funded = {z["event"]: z["i"] for z in account["orders"]}
    assert len(funded) == account["trades"] and not account["insolvent"]
    book, log = {}, {}
    for t in rows:
        k, i, symbol = t["event"], t["i"], t["symbol"]
        book = {s: v for s, v in book.items() if v["last"] > i}
        assert k not in log and i < t["last"]
        if symbol in book:
            status = "symbol"
        elif len(book) >= 2:
            status = "capacity"
        elif not t["payer"]:
            status = "virtual"
        elif k in funded:
            assert i == funded[k]
            status = "funded"
        else:
            status = "budget"
        assert (k in funded) == (status == "funded")
        log[k] = dict(status=status, i=i, last=t["last"], incumbents=[v["event"] for v in book.values()])
        if status in ("funded", "virtual"):
            book[symbol] = t
    assert funded.keys() <= log.keys() and Counter(v["status"] for v in log.values()) == account["status"]
    return log


def compare(rows, proof, before, after):
    assert before["base"] == after["base"]
    old = occupancy([r for r in rows if proof[r["event"]]["keep"]], before)
    new = occupancy(rows, after)
    change = shared.week.prior.movement(before, after)
    assert all(k in old and old[k]["status"] != "funded" for k in change["added"])
    assert all(new[k]["status"] != "funded" for k in change["removed"])
    return dict(change, switches={k: dict(old=old.get(k), new=v) for k, v in new.items() if old.get(k) != v})


def prepare(folder, name, book, cache, market, grid):
    clocks = cache["selection"][name]["clocks"]
    subset = m.rule.source.pc.subset(book, set(clocks["all"]["proof"]))
    groups = dict(m.chain.cc.groups(subset["tickets"]))
    h.prior.early.paired(groups)
    alt = {m.chain.cap.key(t): t for t in subset["alternative"]}
    assert m.ranges((None, None, None, market, grid), folder, name) == cache["stress_bars"][name]
    data, arrays, details = {}, dict(grid=grid), {}
    for label in h.CLOCKS:
        proof, paid = clocks[label]["proof"], set(clocks[label]["paid"])
        items = groups[label]
        assert len(proof) == len(items) and {t["event"] for t in items} == proof.keys()
        for t in items:
            prev = proof[t["event"]]
            assert t["time"] == prev["time"] == grid[t["i"]]
            assert t["price"] == market[t["symbol"]][0][t["i"]]
            check = test.coverage(t["side"], t["price"], t["stop"], *t["targets"])
            assert all(check[k] == prev[k] for k in check)
        keep = retained(proof, paid)
        other = {k for k in keep if not proof[k]["keep"]}
        assert other and other.isdisjoint(paid)
        kept = [t for t in items if t["event"] in keep]
        adverse = m.chain.cap.downside(kept, alt)
        assert len(adverse) == len(kept) and all(a is b for a, b in zip(kept, adverse))
        rows, arrays[label] = m.src.pack_rows(kept, paid, market, grid)
        legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                 release=[z["j"] for z in t["legs"]]) for t in kept}
        original = cache["periods"][name][label]
        assert len(keep & paid) == original["eligible"] and len(keep) == original["kept"]+len(other)
        data[label] = dict(rows=rows, legs=legs, original=len(items), payers=len(paid & keep))
        details[label] = dict(restored=sorted(other), previous=original["kept"])
    (folder/f"{name}.gz").write_bytes(m.c.pack(data))
    np.savez(folder/f"{name}.npz", **arrays)
    return details


def main(root):
    target = root/"okx26-mac-v6-target-payers.json.gz"
    if target.exists():
        raise FileExistsError(target)
    cache = m.p.archive(SOURCE, SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == cache[k] for k in ("risk", "costs", "versions"))
    assert tuple(cache["keys"]) == shared.cover.KEYS and cache["locked"] == shared.cover.KEYS[1]
    assert cache["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    files = (m.__file__, m.src.__file__, m.c.__file__, m.RULE, shared.__file__, shared.week.__file__,
             test.__file__, test.RULE, shared.week.prior.__file__)
    assert all(cache["sources"][p.name] == m.o.sha(p) for p in map(Path, files))
    sources = dict(cache["sources"])
    sources[Path(__file__).name] = m.o.sha(Path(__file__))
    result.update({k: cache[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=[*cache["inputs"], SHA], sources=sources, selection={})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        for name in h.NAMES:
            if name == h.prior.NAME:
                _, (book, market, grid, _, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
            assert [grid[288], grid[-1]] == result["windows"][name]
            info = prepare(folder, name, book, cache, market, grid)
            result["selection"][name] = info
            print(name, len(info["all"]["restored"]), flush=True)
        subprocess.run([m.src.VBT, "-m", shared.MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
        assert result["runtime"] == cache["runtime"]
        for n, period in result["periods"].items():
            inputs = json.loads(gzip.decompress((folder/f"{n}.gz").read_bytes()))
            for label, data in period.items():
                proof = cache["selection"][n]["clocks"][label]["proof"]
                for key, v in data["accounts"].items():
                    before = cache["periods"][n][label]["accounts"][key]
                    v["paired_change"] = compare(inputs[label]["rows"], proof, before, v)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

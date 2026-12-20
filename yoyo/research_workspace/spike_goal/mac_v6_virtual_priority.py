"""Test score-based replacement of unfunded reservations at the locked Mac size.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_virtual_priority <directory>
The seat observer receives only current quotes and releases. Audited Nautilus
tapes supply economics after admission. A positive reservation budget must
be verified for every funding decision or the experiment fails closed.
"""
from math import fsum, isclose
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_funding_distance as source

m, cover, ceiling = source.m, source.cover, source.ceiling
RULE = m.RULE.with_name("MacVirtualPriority.swift")


def stream(rows):
    """Original priority at each delayed quote, after all last-leg releases at this close."""
    events = []
    for t in rows:
        key = dict(event=t["event"], symbol=t["symbol"])
        events.append(dict(key, time=int(t["i"]), kind=1, score=t["score"], payer=t["payer"]))
        events.append(dict(key, time=int(t["last"]), kind=0, score=0, payer=False))
    return sorted(events, key=lambda r: (r["time"], r["kind"], -r["score"], r["event"]))


def decide(events, replace):
    """Use only released identities and original payer status and score at or before this quote."""
    held, result, conflicts = {}, [], []
    for j, update in enumerate(events):
        key, sym = update["event"], update["symbol"]
        if not update["kind"]:
            if sym in held and held[sym][1]["event"] == key:
                del held[sym]
            continue
        evicted = ""
        if sym in held:
            status = "symbol"
        else:
            if len(held) == 2 and update["payer"]:
                virtual = [(v["score"], -i, v) for i, v in held.values() if not v["payer"]]
                if virtual:
                    score, _, weakest = min(virtual)
                    higher = update["score"] > score
                    conflicts.append(dict(event=key, incumbent=weakest["event"], time=update["time"],
                                          margin=update["score"]-score, eligible=higher))
                    if replace and higher:
                        evicted = weakest["event"]
                        del held[weakest["symbol"]]
            if len(held) == 2:
                status = "capacity"
            else:
                status = "funded" if update["payer"] else "virtual"
                held[sym] = (j, update)
        result.append(dict(event=key, status=status, evicted=evicted))
    return result, conflicts


def verify_stream(events, exe):
    """Test a physically clipped observation at every replacement, plus the midpoint."""
    def native(updates):
        raw = json.dumps(updates, allow_nan=False).encode()
        return json.loads(subprocess.check_output([exe], input=raw))

    full, conflicts = decide(events, True)
    assert native(events) == full
    cuts = {events[len(events)//2]["time"]}
    cuts.update(v["time"] for v in conflicts if v["eligible"])
    for cut in sorted(cuts):
        past = [e for e in events if e["time"] <= cut]
        expected = full[:sum(v["kind"] for v in past)]
        assert native(past) == decide(past, True)[0] == expected
    return full, conflicts, sorted(cuts)


def movement(before, after):
    """Attribute the net change after all sizing, including revaluation on retained orders."""
    left = {t["event"]: t["net"] for t in before["orders"]}
    right = {t["event"]: t["net"] for t in after["orders"]}
    added, removed = sorted(right.keys()-left.keys()), sorted(left.keys()-right.keys())
    gain, loss = fsum(right[k] for k in added), fsum(left[k] for k in removed)
    common = fsum(right[k]-left[k] for k in sorted(left.keys() & right.keys()))
    assert isclose(gain-loss+common, after["end"]-before["end"], abs_tol=1e-6)
    return dict(added=added, removed=removed, added_net=gain, removed_net=loss,
                common_change=common, added_wins=sum(right[k] > 0 for k in added))


def account(rows, tape, grid, decisions, folder, bars):
    states = {v["event"]: v["status"] for v in decisions}
    assert len(states) == len(rows) == len(decisions)
    selected = [t for t in rows if states[t["event"]] == "funded"]
    assert all(t["payer"] for t in selected)
    nav, nominal, orders, status = ceiling.run(selected, tape, len(grid))
    assert len(orders) == len(selected) and set(status.values()) == {"funded"}
    record = m.metrics(rows, nav, nominal, orders, states, 2, 7)
    assert not record["insolvent"]
    index = {t["event"]: t for t in rows}
    record["orders"] = [dict(v, net=v["risk"]*index[v["event"]]["pnl"]["net"]) for v in orders]
    record["audit"] = m.audit(selected, tape, grid, "2x7", orders, folder/"risk", folder/"seat", "4/8")
    if bars is not None:
        record["intrabar"] = m.intrabar(nav, orders, index, bars)
        assert record["intrabar"]["wick_dd"] >= record["max_dd"]-1e-9
    return record


def compare(rows, tape, grid, ref, folder, bars=None):
    events = stream(rows)
    base, baseline_conflicts = decide(events, False)
    chosen, conflicts, cuts = verify_stream(events, folder/"priority")
    left = account(rows, tape, grid, base, folder, bars)
    cover.check_original(left, ref, ref["orders"])
    assert left["status"] == ref["status"]
    right = account(rows, tape, grid, chosen, folder, bars)
    diff = movement(left, right)
    diff["direct"] = [d["event"] for d in chosen if d["evicted"]]
    return dict(base=left, priority=right, movement=diff, prefix=cuts, decisions=chosen,
                original_conflicts=baseline_conflicts, conflicts=conflicts, events=events)


def main(root):
    target = root/"okx26-mac-v6-virtual-priority.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = source.archive("peer-payer")
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert old["locked"] == ceiling.LOCKED and all(result[k] == old[k] for k in ("risk", "versions", "costs"))
    assert {k: tuple(v) for k, v in old["windows"].items()} == m.chain.WINDOWS
    for path in map(Path, [source.peer.__file__, m.__file__, ceiling.__file__, m.src.__file__,
                           m.c.__file__, cover.__file__, m.RULE]):
        assert old["sources"][path.name] == m.o.sha(path)
    sources = {**old["sources"], **{v.name: m.o.sha(v) for v in (Path(__file__), Path(source.__file__), RULE)}}
    result.update(locked=ceiling.LOCKED, windows=old["windows"], counts=old["counts"], sources=sources,
                  inputs=[*old["inputs"], source.INPUTS["peer-payer"]], stress_bars=old["stress_bars"],
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True), periods={})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", folder/"priority"], check=True)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        for name in m.EARLIER + m.LATER:
            inputs = start(name)
            raw, _, broad, market, grid = inputs
            assert m.ranges(inputs, folder, name) == old["stress_bars"][name]
            with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as file:
                bars = dict(file)
            book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
            alternative = {m.chain.cap.key(t): t for t in book["alternative"]}
            output = result["periods"][name] = {}
            for label, items in m.chain.cc.groups(book["tickets"]):
                ref = old["periods"][name][label]
                evidence = {t["event"]: t for t in ref["evidence"]}
                subset = [t for t in items if t["event"] in evidence]
                assert len(subset) == len(evidence)
                adverse = m.chain.cap.downside(subset, alternative)
                assert all(a is b for a, b in zip(subset, adverse, strict=True))
                paid = {k for k, t in evidence.items() if t["sign"] > 0}
                rows, tape = m.src.pack_rows(subset, paid, market, grid)
                index = {t["event"]: t for t in subset}
                for row in rows:
                    key = row["event"]
                    assert all(row[k] == evidence[key][k] for k in ("symbol", "model", "i", "last"))
                    assert row["score"] == int(row["score"])
                    row.update(score=int(row["score"]), side=index[key]["side"],
                               release=[leg["j"] for leg in index[key]["legs"]])
                output[label] = compare(rows, tape, grid, ref["base"], folder, bars if label == "all" else None)
            g = output["all"]
            print(name, len(g["original_conflicts"]), len(g["movement"]["direct"]),
                  round(g["priority"]["end"], 2), round(g["priority"]["max_dd"]*100, 2), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

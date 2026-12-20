"""Check first distinct M1 subtype pairs on the registered Mac confirmation stream.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_m1_pair <directory>
The original calendar is intact. M2/M4 cannot start or consume the extra
M1-only opportunity. No future term, fill or funding result enters a pair.
"""
from collections import Counter
from pathlib import Path
import sys

from . import mac_v6_family_first as first

core, m = first.core, first.m
PREFIX = "M1Pair/"
SIDES = {"M1-A": 1, "M1-C": 1, "M1-B": -1, "M1-D": -1}


def paired(rows, origin):
    """Batch closed M1 confirmations by NY week, symbol and side, retaining their subtypes."""
    stream = first.batches(rows, origin)
    subtypes = {q["event"]: q["model"] for q in rows}
    inactive, active = {}, []
    for batch in stream:
        members = []
        for r in batch["rows"]:
            k = r["key"]
            if r["family"] != "M1":
                inactive[k] = dict(signal=batch["time"], symbol=batch["symbol"], side=batch["side"],
                                   model=subtypes[k], reason="other", supplement=False)
                continue
            if SIDES.get(subtypes[k]) != batch["side"]:
                raise ValueError("Unexpected M1 subtype or side")
            members.append(dict(r, family=subtypes[k]))
        if members:
            active.append(dict(batch, rows=members))
    return active, inactive


def check(rows, origin, exe):
    stream, ignored = paired(rows, origin)
    proof, scopes = first.verify(stream, exe)
    assert proof.keys().isdisjoint(ignored) and len(proof)+len(ignored) == len(rows)
    for v in proof.values():
        v["model"] = v.pop("family")
    for scope, batch in scopes.items():
        anchor = {proof[k]["model"] for k in batch["events"]}
        assert len(anchor) in (1, 2)
        if batch["picked"] is not None:
            after = proof[batch["picked"]]
            assert len(anchor) == 1 and after["signal"] > batch["at"] >= origin
            assert after["scope"] == scope and after["model"] not in anchor and after["supplement"]
            assert all(SIDES[v] == after["side"] for v in anchor)
    return {**proof, **ignored}, scopes


def observe(inputs, bars, exe):
    _, broad, _, grid, _, gates, _ = inputs
    rows = [dict(signal=int(grid[t["i"]-1]), event=t["event"], symbol=t["symbol"],
                 side=t["side"], model=t["model"], score=t["score"])
            for t in broad["tickets"] if not t["draw"]]
    for r in rows:
        k = r["event"]
        assert all(r[name] == gates[k][name] for name in ("signal", "symbol", "side"))
    proof, scopes = check(rows, int(grid[288]), exe)
    assert proof.keys() == gates.keys()
    return proof, dict(scopes=scopes, reasons=dict(Counter(q["reason"] for q in proof.values())))


if __name__ == "__main__":
    core.generate(Path(sys.argv[1])/"okx26-mac-v6-m1-pair.json.gz", PREFIX, first.build, observe,
                  [__file__, first.__file__, first.RULE])

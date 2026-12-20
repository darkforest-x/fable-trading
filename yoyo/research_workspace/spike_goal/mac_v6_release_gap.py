"""Bound original quote exposure to an impossible same-bar release.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_release_gap <directory>
Observe only historical price support and fixed assignments. No replacement
fills, hypothetical portfolio, entry selection or price-path choice.
"""
from collections import Counter
from math import isclose
from pathlib import Path
import sys

import numpy as np

from . import mac_v6_minute_order as prior
from . import mac_v6_maker_touch as maker

m = prior.m
SOURCE = m.p.ROOT/"exp-spike-mac-v6-minute-order-okx26-20261220-v1"/"okx26-mac-v6-minute-order.json.gz"
SHA = "bb05a540867b2a2cfde5c1285223be675bd2e30a5f5fd8378acf62effe38b9e2"
STATES = m.p.ROOT/"exp-spike-mac-v6-m3-onset-okx26-20261220-v1"/"okx26-mac-v6-m3-onset.json.gz"
DIGEST = "ccb51a9c31e6a6f8dc8e46ecb9fce52fab99b6e30209736b5e5daaf84c07f2c8"


def earliest(q, rows, step, expiry):
    """Opening time of the first price interval that cannot be ruled out, or expiry."""
    start, side = q["time"], q["side"]
    second, protection = q["targets"][1], q["protected_fill"]
    if start >= expiry or side not in (-1, 1) or list(rows) != list(range(start, expiry, step)):
        raise ValueError("Invalid observation range or incomplete history")
    values = np.asarray([prior.validate(row) for row in rows.values()])
    adverse, favorable = (values[:, 1], values[:, 2]) if side == 1 else (values[:, 2], values[:, 1])
    below = side*(adverse-protection) <= 0
    above = side*(favorable-second) >= 0 if second is not None else np.zeros_like(below)
    possible = np.flatnonzero(below | above)
    if not len(possible):
        return dict(bound=expiry, stop=False, second=False, price_bar=None)
    i = int(possible[0])
    at = start+i*step
    return dict(bound=at, stop=bool(below[i]), second=bool(above[i]), price_bar=rows[at])


def support(q, grade, metadata):
    """Require complete M5 history and exact M1 parity through the relevant ETH bar."""
    start = q["time"]
    end = start+(q["end_i"]-q["last"])*prior.FIVE
    coarse = prior.reference(q["symbol"], start, end)
    five = earliest(q, coarse, prior.FIVE, end)
    info = dict(expiry=end, m5=five)
    if grade == "registered_1m":
        assert q["symbol"] == prior.ETH
        until = min(five["bound"]+prior.FIVE, end)
        fine, meta = prior.read(prior.eth_source(), set(range(start, until, prior.MINUTE)), prior.MINUTE)
        assert meta == metadata
        for t in range(start, until, prior.FIVE):
            block = [fine[u] for u in range(t, t+prior.FIVE, prior.MINUTE)]
            assert prior.aggregate(block) == coarse[t]
        minute = earliest(q, fine, prior.MINUTE, until)
        assert five["bound"] <= minute["bound"] <= end
        assert minute["bound"] < until or five["bound"] == end
        info.update(m1=minute, minutes=fine)
    else:
        assert grade == "provisional_2m" and q["symbol"] != prior.ETH
    return info


def exposure(proof, states, start, bound):
    """Do not count quotes exactly at the next interval's open as strictly earlier."""
    assert states.keys() == proof.keys() and start <= bound
    return [dict(event=k, time=r["time"], payer=r["payer"], state=states[k], symbol=r["symbol"],
                 boundary=r["time"] == bound)
            for k, r in proof.items() if start <= r["time"] <= bound]


def main(root):
    target = root/"okx26-mac-v6-release-gap.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(SOURCE, SHA)
    quotes = m.p.archive(maker.SOURCE, maker.SHA)
    base = m.p.archive(STATES, DIGEST)
    siblings = m.p.archive(prior.SOURCE, prior.SHA)
    assert all(x in old["inputs"] for x in (maker.SHA, prior.SHA))
    for src in (quotes, base, siblings):
        assert all(old[k] == src[k] for k in ("versions", "risk", "windows", "locked", "costs"))
    assert old["sources"][Path(prior.__file__).name] == m.o.sha(Path(prior.__file__))
    result = {k: old[k] for k in ("versions", "risk", "windows", "locked", "costs", "keys")}
    result.update(inputs=[*old["inputs"], SHA, DIGEST], events=[],
                  sources={**old["sources"], Path(__file__).name: m.o.sha(Path(__file__))})
    locked = old["locked"]
    for item in old["events"]:
        if item["status"] != "only_before":
            continue
        q = item["evidence"]
        info = support(q, item["grade"], old["metadata"][q["symbol"]])
        bound = info.get("m1", info["m5"])["bound"]
        case = dict(grade=item["grade"], symbol=q["symbol"], start=q["time"], evidence=info, accounts=[])
        for member in item["members"]:
            n, label, k = (member[f] for f in ("name", "label", "event"))
            witness = siblings["periods"][n][label]["records"][k]
            assert all(q[f] == witness[f] for f in ("time", "side", "symbol", "protected_fill", "targets", "bar"))
            assert q["end_i"]-q["last"] == witness["end_i"]-witness["last"]
            row = quotes["periods"][n][label]
            original = base["periods"][n]["accounts"][label]["base"]
            baseline = row["accounts"][locked]["base"]
            assert original["orders"] == baseline["orders"]
            states = original["states"]
            assert Counter(states.values()) == baseline["status"]
            assert {k for k, s in states.items() if s == "funded"} == {r["event"] for r in baseline["orders"]}
            for key, amount in member["amounts"].items():
                parent, = [r for r in row["accounts"][key]["base"]["orders"] if r["event"] == k]
                assert isclose(.5*parent["units"]*q["protected_fill"], amount)
            seen = exposure(row["proof"], states, q["time"], bound)
            assert (locked in member["amounts"]) == (states[k] == "funded")
            case["accounts"].append(dict(member, quotes=seen))
        print(q["symbol"], (bound-q["time"])//prior.MINUTE, [len(v["quotes"]) for v in case["accounts"]])
        result["events"].append(case)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

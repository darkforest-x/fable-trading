"""Restrict the favorable excursion bound to the existing resting final target.

.venv/bin/python -m yoyo.research_workspace.spike_goal.radar_target <directory>
No outcome changes to native trades. While open a position cannot be marked beyond
the filled final limit. Grant all positive funding even after touching this limit.
"""
import sys
from pathlib import Path

import numpy as np

from . import capital as c
from . import confirmation as m
from . import expanded as e
from . import peers as p
from . import radar_protected as rp
from . import resonance as r

BASE = p.ROOT / "exp-spike-radar-protected-okx26-20261219-v1/okx26-radar-protected.json.gz"
SHA = "f3f964f63761f2776eca49936bf21fd3a7a1c46c5eefd9163664220efad4a0fa"


def limit(t, data, rates, offset):
    loose = rp.label(t, data, rates, offset)
    price, side, target = t["price"], t["side"], t["targets"][1]
    assert side * (target-price) > 0
    assert all(side * (leg["exit_price"]-target) <= 1e-10 for leg in t["legs"])
    start, end = t["i"]-offset+1, loose["cut"]-offset+1
    funding = np.cumsum(np.maximum(0., -side*data[start:end, 3]*rates[start:end]))
    cap = 1 + loose["share"] * c.CAP * (side*(target-price)+funding) / price + 3e-12
    clipped = np.minimum(loose["factors"], cap)
    assert (np.diff(clipped) >= 0).all() and clipped[-1] >= loose["actual_factor"] - 1e-10
    return dict(loose, factors=clipped, capped=float(clipped[-1]), final_target=target)


def validate(src, tight):
    assert src["evidence"] == [{k: v for k, v in t.items() if k not in ("capped", "final_target")}
                               for t in tight["evidence"]]
    for arm, groups in tight["bounds"].items():
        for key, b in groups.items():
            old = src["bounds"][arm][key]
            assert old["count"] == b["count"] and old["blocks"] == b["blocks"]
            assert b["two_slot"] <= old["two_slot"] + 1e-6 and b["unlimited"] <= old["unlimited"] + 1e-6
            b.update(uncapped=old["two_slot"])


def main(path):
    out = path / "okx26-radar-target.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(m.BASE / "okx26-radar-capital.json.gz", m.PREVIOUS)
    new = p.archive(rp.BOTH, rp.SHA)
    before = p.archive(BASE, SHA)
    assert old["risk"] == new["risk"] == before["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP]
    fees = {**c.read(p.BASE, "funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    result = dict(source=SHA, sources=before["sources"], risk=before["risk"], periods={})
    for name in ("primary", "preceding"):
        tight = rp.period(name, old["periods"][name], new["periods"][name], fees, make_label=limit)
        validate(before["periods"][name], tight)
        result["periods"][name] = tight
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

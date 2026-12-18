"""Compare immediate retest observation with the regular H1 refresh at fixed H1 structure.

.venv/bin/python -m yoyo.research_workspace.spike_goal.quarter <directory>
The early observer only consumes pending native M1 waves with a previously closed MSB.
"""
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path

from . import capital as c
from . import confirmation_capital as cc
from . import concurrency as co
from . import depth
from . import depth_capital as dc
from . import observe as o
from . import peers as p
from . import radar
from . import radar_protected as rp
from . import trap_capital as tc

BASE = p.ROOT / "exp-spike-radar-depth-okx26-20261219-v1"
PRIOR = "0b12fd8365f5de1ab4550ee2baf7a348658cf9772d087a071358885b1b0a965c"


def merge(hourly, early):
    """Keep earliest activations, even if the subsequent 5m quote disqualifies a plan."""
    for row in early:
        assert row["t"] % o.QUARTER == 0 and row["t"] % radar.HOUR != 0
        assert row["model"].startswith("M1-") and row["plan_time"] + o.QUARTER == row["t"]
        assert row["msb"] <= row["t"] // radar.HOUR * radar.HOUR
        assert row["close"] == row["reference"]
    first = {}
    for row in sorted(hourly+early, key=lambda r: (r["t"], r["event"])):
        first.setdefault(row["event"], row)
    return list(first.values())


def compare(old, new):
    assert old.keys() <= new.keys()
    summary = {}
    for event, row in new.items():
        prior = old.get(event)
        action = "same"
        if row != prior:
            assert row["model"].startswith("M1-") and row["t"] % radar.HOUR
            assert prior is None or row["t"] < prior["t"]
            action = "earlier" if prior else "new"
        summary[event] = dict(change=action, prior_t=prior and prior["t"],
                              before=bool(prior and "levels" in prior), after="levels" in row)
    return summary


def main(root):
    out = root / "okx26-quarter.json.gz"
    if out.exists():
        raise FileExistsError(out)
    reference = p.archive(BASE / "okx26-depth.json.gz", dc.FEED)
    old = p.archive(rp.BOTH.parent / "okx26-confirmation.json.gz", cc.FEED)
    warnings = p.archive(co.TRAPS.parent / "okx26-radar-trap.json.gz", tc.FEED)
    data = radar.run(compare=True, traps=True, depth=True, quarters=True)
    extra = [b.pop("early") for b in data["batches"]]
    depth.verify(data, old, warnings)
    _, fw, paper = o.load_adapter()
    original = deepcopy(data["batches"])
    radar.decisions(original, fw, paper.MIN_STOP_FRACTION)
    assert original == reference["batches"]
    for batch, early in zip(data["batches"], extra):
        batch["rows"] = merge(batch["rows"], early)
    radar.decisions(data["batches"], fw, paper.MIN_STOP_FRACTION)
    data.update(inputs=[dc.FEED, PRIOR], changes={})
    for name in o.PERIODS:
        new = depth.index(data["batches"], name)
        changes = compare(depth.index(original, name), new)
        data["changes"][name] = changes
        print(name, Counter((d["change"], d["before"], d["after"]) for d in changes.values()))
        print(name, Counter((new[k]["arm"], new[k]["model"]) for k, d in changes.items()
                            if d["after"] and d["change"] != "same"))
    payload = c.pack(data)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

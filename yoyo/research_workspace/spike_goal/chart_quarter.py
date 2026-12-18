"""Replay the standalone native 15m preset with original H1 reference boxes.

.venv/bin/python -m yoyo.research_workspace.spike_goal.chart_quarter <directory>
Compare each original channel separately on the existing Tuesday-through-Sunday
weekly schedule. Reconstruct the registered M1-C subset identically before use.
"""
from collections import Counter
from pathlib import Path
import sys

from . import capital as c
from . import depth
from . import monday_reclaim as m
from . import observe as o
from . import peers as p
from . import radar
from . import reclaim as x
from . import reclaim_capital as rc

BRIDGE = radar.BRIDGE.with_name("chart_quarter.swift.inc")
ARMS = ("V3","V4.2","V4.2-both")


def check(t):
    assert t["arm"] in ARMS and t["t"] % o.QUARTER == 0
    assert t["origin"] < t["t"] and t.get("msb",0) <= t["t"]
    if "plan_time" in t:
        assert t["plan_time"]+o.QUARTER <= t["t"]
        if t["model"].startswith("M1-") and t["plan_time"]+o.QUARTER == t["t"]:
            assert t["reference"] == t["close"]


def comparable(t):
    return {k:v for k,v in t.items() if k not in
            ("ready","broken","extreme","high","low","line","arm","event")}


def verify(data, audit):
    assert data["windows"] == x.WINDOWS
    assert len(data["batches"]) == len(audit["batches"])
    for b,old in zip(data["batches"],audit["batches"]):
        assert b["feed_sha"] == old["feed_sha"] and b["decisions"] == old["decisions"]
        items = [r for r in b["rows"] if r["arm"] == "V4.2" and r["recovery"]]
        assert [comparable(t) for t in items] == [comparable(t) for t in old["rows"]]
    shared = {k:v for k,v in depth.index(data["batches"],"primary").items() if v["t"] >= x.u.START}
    assert shared == {k:v for k,v in depth.index(data["batches"],"recent").items() if v["t"] < x.u.SPLIT}


def main(root):
    out = root/"okx26-chart-quarter.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(m.BASE/"okx26-reclaim.json.gz",rc.FEED)
    data = x.run(BRIDGE,validate=check)
    verify(data,old)
    data.update(reference=rc.FEED)
    for name in x.WINDOWS:
        selected = depth.index(data["batches"],name)
        print(name,Counter(t.get("skip","available") for t in selected.values()))
        for arm in ARMS:
            print(arm,Counter(t["model"] for t in selected.values() if "levels" in t and t["arm"]==arm))
    payload = c.pack(data)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

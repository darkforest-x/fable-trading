"""Supply the two native structural charts with their missing NY Monday prefixes.

.venv/bin/python -m yoyo.research_workspace.spike_goal.chart_monday <directory>
Only the structural observer runs, never the weekly evaluator. Require identical
feed hashes to the registered recovery probe and keep the first event across days.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import chart_quarter as chart
from . import chart_quarter_capital as prior
from . import depth
from . import monday_reclaim as m
from . import monday_reclaim_capital as mc
from . import observe as o
from . import peers as p
from . import radar
from . import reclaim as x

BASE = p.ROOT/"exp-spike-chart-quarter-okx26-20261219-v1"
MONDAY = p.ROOT/"exp-spike-monday-reclaim-okx26-20261219-v1"


def source():
    """Keep the same structural Swift calls, without any decoded weekly range."""
    head = radar.BRIDGE.read_text().split("let msg = try JSONDecoder()")[0]
    body = chart.BRIDGE.read_text()
    a = body.index("    let wk = ")
    b = body.index("    var hour =",a)
    d = body.index("        RadarProbe.reset()", b)
    e = body.index("        for mode in ",d)
    body = (body[:a]+body[b:d]+body[e:]).replace("wk.readyTime + 900","msg.start + 900")
    body = body.replace("3*decisions","2*decisions")
    head = head.replace("    let low, high: Double","")
    assert "msg.start + 900" in body and "PlaybookModelV3Engine" not in body
    assert "V19WeekRange" not in body and "low, high:" not in head
    return head+body


def scan(exe, fw, symbols, b, prefix=False):
    at = b["prefix_check" if prefix else "cutoff"]
    raw, expires, n = radar.payload(fw,symbols,b,at)
    packet = m.strip_prices(raw)
    assert hashlib.sha256(packet).hexdigest() == b["clip_sha" if prefix else "feed_sha"]
    assert expires == b["expires"]
    args = [exe]+(["--exhaustive"] if prefix else [])
    result = json.loads(subprocess.check_output(args,input=packet))
    assert result["decisions"] == (n-1)*((at-b["start"])//o.QUARTER)
    assert result["evaluated"] == 2*result["decisions"]
    for t in result["rows"]:
        assert t["arm"] in chart.ARMS[1:] and b["start"] < t["t"] <= b["start"]+p.DAY
        chart.check(t)
    return result


def changes(before, after):
    assert before.keys() <= after.keys()
    old = {k for k,v in before.items() if "levels" in v}
    new = {k for k,v in after.items() if "levels" in v}
    same = {k for k,v in before.items() if after[k]==v}
    earlier = sorted(before.keys()-same)
    assert all(after[k]["t"] < before[k]["t"] for k in earlier)
    assert all(after[k]["arm"] in chart.ARMS[1:] for k in after.keys()-same)
    keep = same & old
    return dict(add=sorted(new-keep),remove=sorted(old-keep),earlier=earlier,
                newly_seen=sorted(after.keys()-before.keys()),retained=len(keep))


def overlap(h, rolling):
    """A Monday plan active on Nov 30 has a different expiry in the two accounts."""
    assert h.keys() == rolling.keys(),sorted(h.keys() ^ rolling.keys())
    extended = []
    for key,t in h.items():
        later = rolling[key]
        if t != later:
            assert t["expires"] == x.u.SPLIT < later["expires"] and t["week"] == "2026-11-30"
            assert dict(t,expires=later["expires"]) == later, (t,later)
            extended.append(key)
    return sorted(extended)


def merge(old, batches, archive, fw, minimum):
    assert minimum == old["minimum_stop"] == archive["minimum_stop"]
    combined = deepcopy(old["batches"])+batches
    combined.sort(key=lambda b:(b["period"],b["start"],b["cutoff"]))
    for b in combined:
        for t in b["rows"]:
            for key in ("entry","entry_time","levels","skip","week","expires"):
                t.pop(key,None)
    radar.decisions(combined,fw,minimum,x.WINDOWS)
    result = {}
    for name in x.WINDOWS:
        new = depth.index(combined,name)
        change = changes(depth.index(old["batches"],name),new)
        assert [chart.comparable(t) for t in new.values() if t["arm"]=="V4.2" and t["recovery"]] == [
            chart.comparable(r) for r in depth.index(archive["batches"],name).values()]
        result[name] = change
        print(name,{k:len(v) if isinstance(v,list) else v for k,v in change.items()})
    h = {k:t for k,t in depth.index(combined,"primary").items() if t["t"] >= x.u.START}
    rolling = {k:t for k,t in depth.index(combined,"recent").items() if t["t"] < x.u.SPLIT}
    extended = overlap(h,rolling)
    print("Different expiry",len(extended),sum("levels" in rolling[k] for k in extended))
    return dict(old,batches=combined,changes=result,extended=extended)


def main(root):
    out = root/"okx26-chart-monday.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(BASE/"okx26-chart-quarter.json.gz",prior.FEED)
    audit = p.archive(MONDAY/"okx26-monday-reclaim.json.gz",mc.FEED)
    assert all(old[k]==audit[k] for k in ("symbols","first","windows"))
    build,fw,paper = o.load_adapter()
    jobs = [b for b in audit["batches"] if b.get("monday")]
    tasks = {b["feed_sha"]:b for b in jobs}
    with tempfile.TemporaryDirectory() as scratch:
        directory = Path(scratch)
        bridge = directory/"main.swift"
        bridge.write_text(source())
        exe = radar.compile_native(build,directory,depth=True,bridge=bridge)
        sources = dict(engines=radar.ENGINES,bridge=o.sha(bridge),source=o.sha(directory/"Source.swift"),
                       desk=o.DESK,version=subprocess.check_output(["swiftc","--version"],text=True))
        def job(b):
            result = scan(exe,fw,old["symbols"],b)
            if "prefix_check" in b:
                check = scan(exe,fw,old["symbols"],b,True)
                assert check["rows"] == [t for t in result["rows"] if t["t"] <= b["prefix_check"]]
            return result
        with ThreadPoolExecutor(max_workers=3) as pool:
            evaluated = dict(zip(tasks,pool.map(job,tasks.values())))
    merged = [dict(b,**deepcopy(evaluated[b["feed_sha"]])) for b in jobs]
    data = merge(old,merged,audit,fw,paper.MIN_STOP_FRACTION)
    data.update(inputs=[prior.FEED,mc.FEED],monday_sources=sources)
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

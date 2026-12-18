"""Restore only the missing New York Monday clocks of the existing M1-C chart.

.venv/bin/python -m yoyo.research_workspace.spike_goal.monday_reclaim <directory>
Original active events are unchanged. Weekly prices are removed before Swift decoding.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capacity
from . import capital as c
from . import depth
from . import observe as o
from . import peers as p
from . import radar
from . import reclaim as x
from . import reclaim_capital as rc

BASE = p.ROOT/"exp-spike-native-reclaim-okx26-20261219-v1"
PRIOR = "0b99e1cd4057ef0381fe5b196948b3f587a1b8266bc0e4563439453d23613981"


def schedule(window, start, end):
    """Start the new week's independent chart at its first closed M15 bar."""
    now = start
    while now < end:
        w = window(now)
        cut = min(w["end"],end-o.QUARTER)
        if cut >= max(w["start"]+o.QUARTER,start):
            yield w,cut
        assert w["expires"] > now
        now = w["expires"]


def strip_prices(raw):
    data = json.loads(raw)
    for b in data["book"].values():
        del b["high"], b["low"]
    return json.dumps(data,allow_nan=False,separators=(",",":")).encode()


def native(build,root):
    head = radar.BRIDGE.read_text().partition("let msg = try JSONDecoder()")[0]
    field = "    let low, high: Double"
    clock = "msg.start + 86400 + 900"
    body = x.BRIDGE.read_text()
    assert head.count(field) == body.count(clock) == 1
    path = root/"main.swift"
    path.write_text(head.replace(field,"")+body.replace(clock,"msg.start + 900"))
    exe = radar.compile_native(build, root, depth=True, bridge=path)
    return exe, dict(engines=radar.ENGINES, source=o.sha(root/"Source.swift"), bridge=o.sha(path),
                     desk=o.DESK, version=subprocess.check_output(["swiftc","--version"],text=True))


def scan(exe,fw,data,b,at,full=False):
    raw,expires,n = radar.payload(fw,data["symbols"],b,at)
    packet = strip_prices(raw)
    command = [exe]+(["--exhaustive"] if full else [])
    result = json.loads(subprocess.check_output(command,input=packet))
    assert result["decisions"] == (n-1)*((at-b["start"])//o.QUARTER)
    for t in result["rows"]:
        assert b["start"] < t["t"] <= b["start"]+p.DAY
        x.check(t)
    return dict(b,**result,feed_sha=hashlib.sha256(packet).hexdigest(),expires=expires)


def combine(data, jobs, fw, minimum):
    batches = deepcopy(data["batches"])+jobs
    batches.sort(key=lambda b:(b["period"],b["start"],b["cutoff"]))
    for b in batches:
        for t in b["rows"]:
            for key in ("entry","entry_time","levels","skip","week","expires"):
                t.pop(key,None)
    radar.decisions(batches,fw,minimum,x.WINDOWS)
    changes = {}
    for name in x.WINDOWS:
        old = depth.index(data["batches"],name)
        new = depth.index(batches,name)
        assert set(old) <= set(new)
        assert all(new[k] == t for k,t in old.items() if "levels" in t)
        add = [k for k,t in new.items() if "levels" in t and "levels" not in old.get(k,{})]
        assert all(new[k]["plan_time"]+o.QUARTER == new[k]["t"] for k in add)
        changes[name] = dict(add=add, newly_seen=sorted(new.keys()-old.keys()),
                             earlier=[k for k in old if new[k]["t"] < old[k]["t"]])
        print(name,len(add),len(changes[name]["earlier"]))
    return dict(data,batches=batches,changes=changes)


def main(root):
    out = root/"okx26-monday-reclaim.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(BASE/"okx26-reclaim.json.gz",rc.FEED)
    build,fw,paper = o.load_adapter()
    tasks,order = {},[]
    for name,(start,end) in x.WINDOWS.items():
        for w,cut in schedule(fw.week_window,start,end):
            peers = capacity.available(old["first"],w["start"])
            missing = [s for s in old["symbols"] if s not in peers]
            key = (w["start"],cut)
            tasks[key] = dict(week=w["week"],start=w["start"],cutoff=cut,missing=missing)
            order.append((name,key))
    with tempfile.TemporaryDirectory() as scratch:
        exe,sources = native(build,Path(scratch))
        def job(item):
            i,b = item
            result = scan(exe,fw,old,b,b["cutoff"])
            if i%10 == 0 or b["week"] == "2026-11-30":
                at = min(b["start"]+43*o.QUARTER,b["cutoff"])
                check = scan(exe,fw,old,b,at,True)
                assert check["rows"] == [t for t in result["rows"] if t["t"] <= at]
                result.update(clip_sha=check["feed_sha"],prefix_check=at)
            return result
        with ThreadPoolExecutor(max_workers=3) as pool:
            evaluated = dict(zip(tasks,pool.map(job,enumerate(tasks.values()))))
    jobs = [dict(deepcopy(evaluated[key]),period=name,monday=True) for name,key in order]
    data = combine(old,jobs,fw,paper.MIN_STOP_FRACTION)
    data.update(inputs=[rc.FEED],monday_sources=sources,audit=x.review(data))
    payload = c.pack(data)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

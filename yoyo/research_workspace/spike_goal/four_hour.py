"""Examine the existing standalone macOS four-hour preset on the frozen input calendar.

.venv/bin/python -m yoyo.research_workspace.spike_goal.four_hour <directory>
Only observe completed 4H chart closes. Do not change the one-hour freshness
rule even when an earlier auxiliary 15m retest is visible at the decision.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import chart_cloud as cf
from . import chart_monday as mon
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import depth
from . import monday_reclaim as m
from . import observe as o
from . import peers as p
from . import radar
from . import recent as u
from . import reclaim as x

STEP = 4*radar.HOUR
BRIDGE = radar.BRIDGE.with_name("chart_four.swift.inc")


def source():
    head = radar.BRIDGE.read_text().split("let msg = try JSONDecoder()")[0]
    assert head.count("let low, high: Double")==1
    return head.replace("let low, high: Double","let low, high: Double?")+BRIDGE.read_text()


def window(b,at):
    left = b["start"]+(0 if b.get("monday") else p.DAY)
    assert left<=at<=b["cutoff"]<b["expires"]
    return range((left//STEP+1)*STEP,at+1,STEP)


def scan(exe,fw,symbols,b,short=False):
    at = b["prefix_check" if short else "cutoff"]
    raw,expires,n = radar.payload(fw,symbols,b,at)
    args = [exe]
    if b.get("monday"):
        raw = m.strip_prices(raw)
        args.append("--monday")
    assert expires==b["expires"]
    assert hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    result = json.loads(subprocess.check_output(args,input=raw))
    ticks = window(b,at)
    assert result["decisions"] == n*len(ticks)
    for t in result["rows"]:
        chart.check(t)
        assert t["t"] in ticks and t["origin"]%STEP==0
        assert not (b.get("monday") and t["arm"]=="V3")
    return result


def extract(old,build,fw,paper,*,bridge_source=source,scan_fn=scan,transform=None):
    assert old["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert {k:tuple(v) for k,v in old["windows"].items()}==x.WINDOWS
    unique = {b["feed_sha"]:b for b in old["batches"]}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        path = root/"main.swift"
        path.write_text(bridge_source())
        exe = radar.compile_native(build,root,depth=True,bridge=path,transform=transform)
        meta = dict(bridge=o.sha(path),generated=o.sha(root/"Source.swift"),engines=radar.ENGINES,
                    desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        def job(b):
            result = scan_fn(exe,fw,old["symbols"],b)
            if b.get("prefix_check"):
                check = scan_fn(exe,fw,old["symbols"],b,True)
                assert check["rows"]==[r for r in result["rows"] if r["t"]<=b["prefix_check"]]
            return result
        with ThreadPoolExecutor(max_workers=3) as pool:
            index = {}
            for key,result in zip(unique,pool.map(job,unique.values())):
                index[key]=result
                if len(index)%20==0:
                    print(len(index),len(unique),flush=True)
    batches = []
    for b in old["batches"]:
        record = {k:v for k,v in b.items() if k not in ("rows","clocks","steps","decisions","evaluated")}
        batches.append(dict(record,**deepcopy(index[b["feed_sha"]])))
    radar.decisions(batches,fw,paper.MIN_STOP_FRACTION,x.WINDOWS)
    prior = {k:r for k,r in depth.index(batches,"primary").items() if r["t"]>=u.START}
    now = {k:r for k,r in depth.index(batches,"recent").items() if r["t"]<u.SPLIT}
    stats = dict(inputs=len(index),clips=sum(bool(b.get("prefix_check")) for b in unique.values()),
                 shared=len(prior),extended=mon.overlap(prior,now),
                 **{k:sum(r[k] for r in index.values()) for k in ("decisions","evaluated")})
    print(stats,flush=True)
    for name in x.WINDOWS:
        rows = list(depth.index(batches,name).values())
        print(name,Counter(t.get("skip","eligible") for t in rows),
              Counter(t["arm"] for t in rows if "levels" in t),flush=True)
    return dict(batches=batches,native=meta,validation=stats,windows=x.WINDOWS,symbols=old["symbols"],
                first=old["first"],minimum_stop=paper.MIN_STOP_FRACTION,input=cm.FEED)


def main(root):
    out = root/"okx26-four-hour.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED)
    data = extract(old,*o.load_adapter())
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

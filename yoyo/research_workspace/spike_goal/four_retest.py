"""Observe the existing 4H M1 condition as a closed 15m retest becomes visible.

.venv/bin/python -m yoyo.research_workspace.spike_goal.four_retest <directory>
The 4H prefix, BTC input, range and lines stay frozen for the following
fifteen quarters. Only a pending annotation with the same identity can fire.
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
from . import chart_monday as mon
from . import chart_quarter as chart
from . import depth
from . import four_hour as h
from . import monday_reclaim as m
from . import observe as o
from . import peers as p
from . import radar
from . import recent as u
from . import reclaim as x

BASE = p.ROOT/"exp-spike-four-hour-okx26-20261219-v1"
FEED = "c60242fc26df49b7df71e2d5b65c9faeca71374fa66d0aec41f499d045756438"


def source():
    body = h.source()
    native = radar.BRIDGE.read_text()
    advance = native[native.index("func advanceRetests"):native.index("var checks = 0")]
    advance = advance.replace("guard quarters else { return }","")
    advance = advance.replace("cut + 2700","cut + step - 900")
    advance = advance.replace("let q = closed(bars", "guard at > left else { continue }\n        let q = closed(bars")
    assert "cut + step - 900" in advance and "guard at > left" in advance
    body = body.replace("var decisions = 0","var decisions = 0\nvar early = Observer()\n"+advance)
    body = body.replace("from: first,", "from: first - step,")
    body = body.replace("decisions += 1","if at > left { decisions += 1 }")
    body = body.replace("if !isMonday {","if !isMonday && at > left {")
    for method,arm in [("V3",'"V3"'),("V4","mode == .singleSide ? \"V4.2\" : \"V4.2-both\"")]:
        start = body.index("            RadarProbe.reset()\n            let snapshot = PlaybookModel"+method)
        end = body.index("\n        }",start)
        block = body[start:end]
        call = block.split("let snapshot = ")[1].split("\n            collect(")[0]
        assert call.count("m15Candles: q")==call.count("cutoffTime: at")==1
        call = call.replace("m15Candles: q","m15Candles: sub").replace("cutoffTime: at","cutoffTime: tick")
        block = f"""            func evaluate(_ sub: [Candle], _ tick: Double) -> PlaybookV3LiveRadar? {{
                RadarProbe.reset()
                return {call}.liveRadar
            }}
            let head = evaluate(q,at)
            if at > left {{ collect({arm}, sym, at, price, head) }}
            advanceRetests({arm}, sym, at, a.q, head, evaluate)"""
        body = body[:start]+block+body[end:]
    return body.replace('["rows":observer.rows,','["rows":observer.rows, "early":early.rows,')


def checked(t):
    chart.check(t)
    assert t["model"].startswith("M1-") and t["t"]%h.STEP!=0
    assert t["plan_time"]+o.QUARTER==t["t"] and t["close"]==t["reference"]
    assert t["msb"]<=t["t"]//h.STEP*h.STEP and t["origin"]%h.STEP==0


def scan(exe,fw,symbols,b,short=False):
    at = b["prefix_check" if short else "cutoff"]
    raw,expiry,n = radar.payload(fw,symbols,b,at)
    args = [exe]
    if b.get("monday"):
        raw = m.strip_prices(raw)
        args.append("--monday")
    assert expiry==b["expires"] and hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    result = json.loads(subprocess.check_output(args,input=raw))
    assert result["decisions"]==n*len(h.window(b,at))
    assert result["rows"]==[trim(r) for r in b["rows"] if r["t"]<=at]
    for t in result["early"]:
        checked(t)
        assert b["start"]+(0 if b.get("monday") else p.DAY)<t["t"]<=at
        assert not (b.get("monday") and t["arm"]=="V3")
    return result["early"]


def trim(r):
    return {k:v for k,v in r.items() if k not in ("skip","entry","entry_time","levels","week","expires")}


def change(before,after):
    assert before.keys()<=after.keys()
    delta = {}
    for key,t in after.items():
        old = before.get(key)
        if old==t:
            continue
        checked(t)
        assert old is None or t["t"]<old["t"]
        delta[key] = dict(former=old and old["t"],now=t["t"],previous=old and old.get("skip","eligible"),
                          outcome=t.get("skip","eligible"))
    return delta


def extract(old,build,fw,paper):
    assert old["minimum_stop"]==paper.MIN_STOP_FRACTION
    unique = {b["feed_sha"]:b for b in old["batches"]}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        path = root/"main.swift"
        path.write_text(source())
        exe = radar.compile_native(build,root,depth=True,quarters=True,bridge=path)
        meta = dict(bridge=o.sha(path),generated=o.sha(root/"Source.swift"),engines=radar.ENGINES,
                    desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        def job(b):
            result = scan(exe,fw,old["symbols"],b)
            if b.get("prefix_check"):
                assert scan(exe,fw,old["symbols"],b,True)==[r for r in result if r["t"]<=b["prefix_check"]]
            return result
        with ThreadPoolExecutor(max_workers=3) as pool:
            index = {}
            for key,result in zip(unique,pool.map(job,unique.values())):
                index[key]=result
                if len(index)%20==0:
                    print(len(index),len(unique),flush=True)
    batches = []
    for b in old["batches"]:
        rows = [trim(t) for t in b["rows"]]+deepcopy(index[b["feed_sha"]])
        rows.sort(key=lambda r:(r["t"],r["event"]))
        batches.append(dict(b,rows=rows))
    radar.decisions(batches,fw,paper.MIN_STOP_FRACTION,x.WINDOWS)
    prior = {k:r for k,r in depth.index(batches,"primary").items() if r["t"]>=u.START}
    now = {k:r for k,r in depth.index(batches,"recent").items() if r["t"]<u.SPLIT}
    stats = dict(inputs=len(index),clips=sum(bool(b.get("prefix_check")) for b in unique.values()),
                 shared=len(prior),extended=mon.overlap(prior,now),
                 original=sum(len(b["rows"]) for b in unique.values()),early=sum(map(len,index.values())))
    print(stats,flush=True)
    changes = {}
    for name in x.WINDOWS:
        rows = depth.index(batches,name)
        changes[name] = change(depth.index(old["batches"],name),rows)
        print(name,Counter((t["previous"],t["outcome"]) for t in changes[name].values()),
              Counter(t["arm"] for t in rows.values() if "levels" in t),flush=True)
    return dict(old,batches=batches,native=meta,input=FEED,validation=stats,changes=changes)


def main(root):
    out = root/"okx26-four-retest.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(BASE/"okx26-four-hour.json.gz",FEED)
    data = extract(old,*o.load_adapter())
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Observe the existing desktop structural 5m preset in isolation.

.venv/bin/python -m yoyo.research_workspace.spike_goal.structure_five <directory>
Reaggregate the raw constituents back to the archived 15m packet. The two
extra 5m closes at a truncated boundary cannot add a completed H1 or H4 bar.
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
from . import chart_quarter as chart
from . import depth
from . import four_retest as f
from . import monday_reclaim as m
from . import observe as o
from . import peers as p
from . import radar
from . import recent as u
from . import reclaim as x

BRIDGE = radar.BRIDGE.with_name("structure_five.swift.inc")
ARMS = chart.ARMS[1:]


def source():
    head = radar.BRIDGE.read_text().partition("let msg = try JSONDecoder()")[0]
    assert head.count("    let low, high: Double")==1
    return head.replace("    let low, high: Double","")+BRIDGE.read_text()


def boundary(b,short,*,windows=None):
    at = b["prefix_check" if short else "cutoff"]
    limit = min(b["expires"],(x.WINDOWS if windows is None else windows)[b["period"]][1])
    if b.get("monday"):
        assert at<=b["start"]+p.DAY
    if not short and at<limit-o.QUARTER:
        assert b.get("monday") and at==b["start"]+p.DAY
    end = limit-o.FIVE if not short and at==limit-o.QUARTER else at
    assert at<=end<limit and at//radar.HOUR==end//radar.HOUR
    return at,end


def constituents(fw,rows,old):
    assert len(rows)//3==len(old)
    for bar,q in zip(fw.aggregate_5m_candles(rows,3),old):
        assert q["time"]*1000==bar["time"]
        assert all(q[k]==bar[k] for k in ("open","high","low","close","volume"))
    return [dict(time=t//1000,open=a,high=b,low=d,close=e,volume=v,confirmed=True,first_week=False)
            for t,a,b,d,e,v in rows]


def scan(exe,fw,symbols,b,short=False,*,windows=None):
    at,end = boundary(b,short,windows=windows)
    raw,expiry,n = radar.payload(fw,symbols,b,at)
    args = [exe]
    if b.get("monday"):
        raw = m.strip_prices(raw)
        args.append("--monday")
    if short:
        args.append("--exhaustive")
    assert expiry==b["expires"] and hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    msg = json.loads(raw)
    msg["cut"] = end//1000
    for s,data in msg["book"].items():
        with fw.connect(o.RUNTIME,s) as db:
            rows = fw._read(db,s,"5m",o.FIVE,b["start"]-5*p.DAY,end)
        data["q"] = constituents(fw,rows,data["q"])
        data.pop("low",None)
        data.pop("high",None)
    blob = json.dumps(msg,allow_nan=False,separators=(",",":")).encode()
    result = json.loads(subprocess.check_output(args,input=blob))
    left = b["start"]+(0 if b.get("monday") else p.DAY)
    assert result["decisions"]==n*((end-left)//o.FIVE)
    assert result["evaluated"]<=2*result["decisions"]
    if short:
        assert result["evaluated"]==2*result["decisions"]
    for r in result["rows"]:
        assert r["arm"] in ARMS and left<r["t"]<=end and r["t"]%o.FIVE==0
        assert r["origin"]<r["t"] and r.get("msb",0)<=r["t"] and r["origin"]%o.FIVE==0
        if "plan_time" in r:
            assert r["plan_time"]+o.FIVE<=r["t"]
    return dict(result,until=end,five_sha=hashlib.sha256(blob).hexdigest())


def validate(batches):
    earlier = {k:r for k,r in depth.index(batches,"primary").items() if r["t"]>=u.START}
    now = {k:r for k,r in depth.index(batches,"recent").items() if r["t"]<u.SPLIT}
    assert earlier.keys()==now.keys()
    extended = []
    for k,a in earlier.items():
        b = now[k]
        if a!=b:
            assert a["expires"]==u.SPLIT<b["expires"] and f.trim(a)==f.trim(b)
            if dict(a,expires=b["expires"])!=b:
                assert a["skip"]=="expired" and a["t"]+o.FIVE==u.SPLIT
            extended.append(k)
    return dict(shared=len(earlier),extended=sorted(extended))


def extract(old,build,fw,paper):
    assert old["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert {k:tuple(v) for k,v in old["windows"].items()}==x.WINDOWS
    unique = {b["feed_sha"]:b for b in old["batches"]}
    assert all(boundary(b,False)==boundary(unique[b["feed_sha"]],False) for b in old["batches"])
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        path = root/"main.swift"
        path.write_text(source())
        exe = radar.compile_native(build,root,depth=True,bridge=path)
        meta = dict(bridge=o.sha(path),generated=o.sha(root/"Source.swift"),engines=radar.ENGINES,
                    desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        def job(b):
            full = scan(exe,fw,old["symbols"],b)
            if b.get("prefix_check"):
                clip = scan(exe,fw,old["symbols"],b,True)
                assert clip["rows"]==[r for r in full["rows"] if r["t"]<=clip["until"]]
                full.update(clip_five_sha=clip["five_sha"],clipped=len(clip["rows"]))
            return full
        index = {}
        with ThreadPoolExecutor(max_workers=3) as pool:
            for key,result in zip(unique,pool.map(job,unique.values())):
                index[key] = result
                if len(index) in (1,2) or len(index)%10==0:
                    print(len(index),len(unique),len(result["rows"]),flush=True)
    batches = [dict(b,**deepcopy(index[b["feed_sha"]])) for b in old["batches"]]
    radar.decisions(batches,fw,paper.MIN_STOP_FRACTION,x.WINDOWS)
    stats = validate(batches)
    stats.update(inputs=len(index),clips=sum("clipped" in r for r in index.values()),
                 **{k:sum(r.get(k,0) for r in index.values()) for k in ("decisions","evaluated","clipped")})
    print({k:v if k!="extended" else len(v) for k,v in stats.items()},flush=True)
    for name in x.WINDOWS:
        rows = list(depth.index(batches,name).values())
        print(name,Counter(t.get("skip","eligible") for t in rows),
              Counter((t["arm"],t["model"]) for t in rows if "levels" in t),flush=True)
    return dict(batches=batches,native=meta,validation=stats,windows=x.WINDOWS,symbols=old["symbols"],
                first=old["first"],minimum_stop=paper.MIN_STOP_FRACTION,input=f.FEED)


def main(root):
    out = root/"okx26-structure-five.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(f.BASE/"okx26-four-hour.json.gz",f.FEED)
    data = extract(old,*o.load_adapter())
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

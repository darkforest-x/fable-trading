"""Measure V3 directly on closed five-minute bars, separately from the normal M15-backed route.

.venv/bin/python -m yoyo.research_workspace.spike_goal.week_five <directory>
The direct evaluation is a research candidate using the existing fallback.
No app switch or missing auxiliary feed is assumed in the baseline.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import chart_btc_capital as bc
from . import chart_capacity as mk
from . import chart_cloud as cf
from . import chart_mac_half as mac
from . import chart_monday_capital as cm
from . import depth
from . import four_retest as f
from . import lower_paid as lp
from . import observe as o
from . import peers as p
from . import radar
from . import reclaim as x
from . import structure_five as five
from . import structure_five_capital as sc

BRIDGE = radar.BRIDGE.with_name("week_five.swift.inc")


def source():
    body = radar.BRIDGE.read_text().partition("let msg = try JSONDecoder()")[0]
    assert body.count("let h, q, f: [Candle]")==1
    return body.replace("let h, q, f: [Candle]","let h, q, f, bars: [Candle]")+BRIDGE.read_text()


def packet(fw,symbols,b,short):
    at,end = five.boundary(b,short)
    raw,expiry,n = radar.payload(fw,symbols,b,at)
    assert not b.get("monday") and expiry==b["expires"]
    assert hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    msg = json.loads(raw)
    msg["cut"] = end//1000
    for s,a in msg["book"].items():
        with fw.connect(o.RUNTIME,s) as db:
            rows = fw._read(db,s,"5m",o.FIVE,b["start"]-5*p.DAY,end)
        a["bars"] = five.constituents(fw,rows,a["q"])
    compact = dict(msg,book={s:dict({k:v for k,v in a.items() if k not in ("low","high","bars")},q=a["bars"])
                              for s,a in msg["book"].items()})
    check = json.dumps(compact,allow_nan=False,separators=(",",":")).encode()
    assert hashlib.sha256(check).hexdigest()==b["clip_five_sha" if short else "five_sha"]
    return json.dumps(msg,allow_nan=False,separators=(",",":")).encode(),end,n


def verify(actual,old,until):
    expected = [f.trim(r) for r in old if r["arm"]=="V3" and r["t"]<=until]
    sort = lambda r:(r["t"],r["event"])
    assert sorted(actual,key=sort)==sorted(expected,key=sort)
    return len(expected)


def scan(exe,fw,symbols,b,baseline,short=False):
    data,end,n = packet(fw,symbols,b,short)
    result = json.loads(subprocess.check_output([exe],input=data))
    start = b["start"]+p.DAY
    assert result["decisions"]==n*((end-start)//o.FIVE)
    assert result["quarters"]==n*((end-start)//o.QUARTER)
    result["verified"] = verify(result.pop("reference"),baseline,end)
    for r in result["rows"]:
        assert r["arm"]=="V3" and start<r["t"]<=end and r["t"]%o.FIVE==0
        assert r["origin"]<r["t"] and r["origin"]%o.FIVE==0 and r.get("msb",0)<=r["t"]
        if "plan_time" in r:
            assert r["plan_time"]+o.FIVE<=r["t"]
    return dict(result,until=end,dual_sha=hashlib.sha256(data).hexdigest())


def inputs():
    feed = p.archive(lp.FIVE/"okx26-structure-five.json.gz",sc.FEED)
    prior = p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED)
    btc = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    assert len(feed["batches"])==len(prior["batches"])==len(btc["batches"])
    baseline,batches = {},[]
    for b,a,z in zip(feed["batches"],prior["batches"],btc["batches"]):
        assert b["feed_sha"]==a["feed_sha"]==z["feed_sha"]
        if b.get("monday"):
            assert not any(r["arm"]=="V3" for r in a["rows"]+z["rows"])
            continue
        baseline[b["feed_sha"]] = a["rows"]+z["rows"]
        batches.append({k:v for k,v in b.items() if k not in ("rows","evaluated","clipped","decisions","until")})
    return feed,batches,baseline


def main(root):
    out = root/"okx26-week-five.json.gz"
    if out.exists():
        raise FileExistsError(out)
    build,fw,paper = o.load_adapter()
    assert o.sha(mac.TAB)==mac.TAB_SHA
    feed,batches,prior = inputs()
    assert feed["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert {k:tuple(v) for k,v in feed["windows"].items()}==x.WINDOWS
    unique = {b["feed_sha"]:b for b in batches}
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        path = work/"main.swift"
        path.write_text(source())
        exe = radar.compile_native(build,work,depth=True,bridge=path)
        meta = dict(bridge=o.sha(path),generated=o.sha(work/"Source.swift"),engines=radar.ENGINES,
                    tab=mac.TAB_SHA,desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        code = hashlib.sha256(c.pack([meta,o.sha(Path(__file__)),sc.FEED,cm.FEED,bc.FEED])).hexdigest()
        def job(b):
            key = b["feed_sha"]
            cache = root/f".prefix-{code}-{key}.json.gz"
            if not cache.exists():
                full = scan(exe,fw,feed["symbols"],b,prior[key])
                if b.get("prefix_check"):
                    clip = scan(exe,fw,feed["symbols"],b,prior[key],True)
                    assert clip["rows"]==[r for r in full["rows"] if r["t"]<=clip["until"]]
                    full.update(clip_sha_dual=clip["dual_sha"],clipped=len(clip["rows"]))
                with cache.open("xb") as stream:
                    stream.write(c.pack(full))
            return cache
        records,caches = {},[]
        with ThreadPoolExecutor(max_workers=3) as pool:
            for key,cache in zip(unique,pool.map(job,unique.values())):
                with gzip.open(cache) as stream:
                    records[key] = json.load(stream)
                caches.append(cache)
                print(len(records),len(unique),len(records[key]["rows"]),flush=True)
    batches = [dict(b,**deepcopy(records[b["feed_sha"]])) for b in batches]
    radar.decisions(batches,fw,paper.MIN_STOP_FRACTION,x.WINDOWS)
    stats = five.validate(batches)
    stats.update(inputs=len(records),clips=sum("clipped" in r for r in records.values()),
                 **{k:sum(r.get(k,0) for r in records.values()) for k in ("decisions","quarters","clipped","verified")})
    print({k:v if k!="extended" else len(v) for k,v in stats.items()},flush=True)
    for name in x.WINDOWS:
        rows = list(depth.index(batches,name).values())
        print(name,len(rows),Counter(t["model"] for t in rows if "levels" in t),flush=True)
    result = dict(batches=batches,native=meta,validation=stats,windows=x.WINDOWS,symbols=feed["symbols"],
                  first=feed["first"],minimum_stop=paper.MIN_STOP_FRACTION,inputs=[sc.FEED,cm.FEED,bc.FEED])
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Compare Mac native stage-two alerts on common causal hourly forecasts.

.venv/bin/python -m yoyo.research_workspace.spike_goal.pending_zone <directory>
Quotes are observations at five-minute closes only. Native deadlines stand.
Use pinned OKX26 order within each available week, not the owner's watchlist.
"""
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile

from . import capital as c
from . import depth
from . import local_lower as lp
from . import observe as o
from . import peers as p
from . import radar
from . import reclaim as x
from . import structure_five as s

SOURCE = p.ROOT/"exp-spike-local-five-okx26-20261219-v1"/"okx26-local-five.json.gz"
ALERT = o.ROOT/"yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core/LocalSignalAlertEngine.swift"
ALERT_SHA = "50df740d05e44f1c8ffdb4311dfe810a1db3a8a6d1e48a8751d1d91ec72976ff"
BRIDGE = radar.BRIDGE.with_name("pending_zone.swift.inc")
ARMS = ("Deep15","Zone5")


def source():
    base = radar.BRIDGE.read_text().split("let msg = try JSONDecoder()")[0]
    head = base.split("struct Observer")[0]
    head = head.replace("let h, q, f: [Candle]","let h, q, f: [Candle]\n    let prices: [Double]")
    head = head.replace("let week: String","let week: String\n    let symbols: [String]")
    return head+base[base.index("func closed("):]+BRIDGE.read_text()


def validate(res,ready,end):
    watches = {r["watch"]:r for r in res["watches"]}
    unique = defaultdict(set)
    assert len(watches)==len(res["watches"])
    for r in watches.values():
        assert ready<r["t"]<=end and r["t"]%radar.HOUR==0
        unique[r["side"]].add(r["symbol"])
        assert len(unique[r["side"]])==r["breadth"]
    done = {(t["watch"],t["arm"]):t for t in res["terminal"]}
    assert len(done)==len(res["terminal"])
    for (k,arm),t in done.items():
        assert arm in ARMS and watches[k]["t"]<t["t"]<=min(watches[k]["deadline"],end)
    for r in res["rows"]:
        q = watches[r["watch"]]
        assert r["msb"]==q["t"] and r["origin"]<r["msb"]<r["t"]
        assert all(r[k]==q[k] for k in ("side","symbol","model","stop","mid","target","breadth"))
        finish = done[(r["watch"],r["arm"])]
        assert finish["reason"]=="trigger" and r["t"]==finish["t"]
        if r["arm"]=="Deep15":
            assert r["t"]%o.QUARTER==0 and r["deep"]
        else:
            assert r["t"]%o.FIVE==0 and r["t"]<q["deadline"]
    assert sum(t["reason"]=="trigger" for t in done.values())==len(res["rows"])


def scan(exe,fw,symbols,b,short=False):
    at,end = s.boundary(b,short)
    raw,expiry,n = radar.payload(fw,symbols,b,at)
    assert expiry==b["expires"] and hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    msg = json.loads(raw)
    ready = b["start"]+p.DAY
    msg.update(cut=end//1000,symbols=[k for k in symbols if k in msg["book"]])
    assert n==len(msg["symbols"])
    for sym,book in msg["book"].items():
        with fw.connect(o.RUNTIME,sym) as db:
            rows = fw._read(db,sym,"5m",o.FIVE,b["start"]-5*p.DAY,end)
        assert len(rows)==(end-(b["start"]-5*p.DAY))//o.FIVE
        s.constituents(fw,rows,book["q"])
        book["prices"] = [r[4] for r in rows if r[0]>=ready]
        assert len(book["prices"])==(end-ready)//o.FIVE
    blob = json.dumps(msg,allow_nan=False,separators=(",",":")).encode()
    result = json.loads(subprocess.check_output([exe],input=blob))
    assert result["decisions"]==n*((end-ready)//radar.HOUR)
    validate(result,ready,end)
    return dict(result,until=end,packet=hashlib.sha256(blob).hexdigest())


def main(root):
    out = root/"okx26-pending-zone.json.gz"
    if out.exists():
        raise FileExistsError(out)
    assert o.sha(ALERT)==ALERT_SHA
    old = p.archive(SOURCE,lp.LOCAL["5m"][1])
    build,fw,paper = o.load_adapter()
    assert old["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert {k:tuple(v) for k,v in old["windows"].items()}==x.WINDOWS
    batches = [b for b in old["batches"] if not b.get("monday")]
    unique = {b["feed_sha"]:b for b in batches}
    assert all(s.boundary(b,False)==s.boundary(unique[b["feed_sha"]],False) for b in batches)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        main_file = folder/"main.swift"
        main_file.write_text(source())
        exe = radar.compile_native(build,folder,bridge=main_file)
        meta = dict(bridge=o.sha(main_file),generated=o.sha(folder/"Source.swift"),engines=radar.ENGINES,
                    alert=ALERT_SHA,desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        def job(b):
            res = scan(exe,fw,old["symbols"],b)
            if b.get("prefix_check"):
                clipped = scan(exe,fw,old["symbols"],b,True)
                for key in ("rows","watches","terminal"):
                    assert clipped[key]==[t for t in res[key] if t["t"]<=clipped["until"]]
                res.update(clip_packet=clipped["packet"],clipped=len(clipped["rows"]))
            return res
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = dict(zip(unique,pool.map(job,unique.values())))
    keys = ("week","period","start","expires","cutoff","missing","feed_sha","prefix_check","clip_sha")
    data = [dict({k:b[k] for k in keys if k in b},**deepcopy(results[b["feed_sha"]])) for b in batches]
    radar.decisions(data,fw,paper.MIN_STOP_FRACTION,x.WINDOWS)
    stats = s.validate(data)
    stats.update(inputs=len(unique),clips=sum("clipped" in v for v in results.values()),
                 decisions=sum(v["decisions"] for v in results.values()))
    print(stats,flush=True)
    for name in x.WINDOWS:
        rows = list(depth.index(data,name).values())
        print(name,Counter((r["arm"],r.get("skip","eligible")) for r in rows),flush=True)
    result = dict(batches=data,native=meta,validation=stats,windows=x.WINDOWS,symbols=old["symbols"],
                  minimum_stop=paper.MIN_STOP_FRACTION,input=lp.LOCAL["5m"][1])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

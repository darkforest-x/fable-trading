"""Replay V4.2's existing same-chart box switch on the locked 5m packets.

.venv/bin/python -m yoyo.research_workspace.spike_goal.local_five <directory>
The prefix probes recompute the native ranges directly through every clipped
decision, checking the active range including confirmation and invalidation.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import depth
from . import observe as o
from . import peers as p
from . import radar
from . import reclaim as x
from . import structure_five as s
from . import structure_five_capital as a

BASE = p.ROOT/"exp-spike-structure-five-okx26-20261219-v1"
BRIDGE = radar.BRIDGE.with_name("local_boxes.swift.inc")


def source(period):
    assert period in ("m5","m15")
    head = radar.BRIDGE.read_text().partition("let msg = try JSONDecoder()")[0]
    body = BRIDGE.read_text()
    marker = "let period = CandlePeriod.m5"
    assert head.count("    let low, high: Double")==1 and body.count(marker)==1
    return head.replace("    let low, high: Double","")+body.replace(marker,"let period = CandlePeriod."+period)


def scan(exe,fw,symbols,b,short=False):
    result = s.scan(exe,fw,symbols,b,short)
    assert result["five_sha"]==b["clip_five_sha" if short else "five_sha"]
    assert result["until"]==(b["prefix_check"] if short else b["until"])
    return result


def extract(old,digest,period,scanner,build,fw,paper,*,source_factory=source):
    assert old["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert {k:tuple(v) for k,v in old["windows"].items()}==x.WINDOWS
    unique = {b["feed_sha"]:b for b in old["batches"]}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        path = root/"main.swift"
        path.write_text(source_factory(period))
        exe = radar.compile_native(build,root,depth=True,bridge=path)
        meta = dict(bridge=o.sha(path),generated=o.sha(root/"Source.swift"),engines=radar.ENGINES,
                    desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        def job(b):
            full = scanner(exe,fw,old["symbols"],b)
            assert full["decisions"]==b["decisions"] and full["checks"]>0
            if b.get("prefix_check"):
                clip = scanner(exe,fw,old["symbols"],b,True)
                assert clip["checks"]==2*clip["decisions"]==clip["evaluated"]
                assert clip["rows"]==[r for r in full["rows"] if r["t"]<=clip["until"]]
                full.update(clipped=len(clip["rows"]),direct_checks=clip["checks"])
            return full
        index = {}
        with ThreadPoolExecutor(max_workers=3) as pool:
            for key,result in zip(unique,pool.map(job,unique.values())):
                index[key] = result
                if len(index) in (1,2) or len(index)%10==0:
                    print(period,len(index),len(unique),len(result["rows"]),flush=True)
    batches = []
    for b in old["batches"]:
        meta_keys = ("week","period","start","expires","prefix_check","missing","cutoff","clip_sha",
                     "feed_sha","clip_five_sha","monday")
        ref = {k:b[k] for k in meta_keys if k in b}
        batches.append(dict(ref,**deepcopy(index[b["feed_sha"]])))
    radar.decisions(batches,fw,paper.MIN_STOP_FRACTION,x.WINDOWS)
    stats = s.validate(batches)
    stats.update(inputs=len(index),clips=sum("clipped" in r for r in index.values()),
                 **{k:sum(r.get(k,0) for r in index.values()) for k in
                    ("decisions","evaluated","clipped","checks","direct_checks")})
    print({k:v if k!="extended" else len(v) for k,v in stats.items()},flush=True)
    for name in x.WINDOWS:
        rows = list(depth.index(batches,name).values())
        print(name,Counter(t.get("skip","eligible") for t in rows),
              Counter((t["arm"],t["model"]) for t in a.available(rows)),flush=True)
    return dict(batches=batches,native=meta,validation=stats,windows=x.WINDOWS,symbols=old["symbols"],
                first=old["first"],minimum_stop=paper.MIN_STOP_FRACTION,input=digest,period=period)


def main(root):
    out = root/"okx26-local-five.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(BASE/"okx26-structure-five.json.gz",a.FEED)
    data = extract(old,a.FEED,"m5",scan,*o.load_adapter())
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

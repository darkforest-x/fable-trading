"""Follow the observed Mac M30 breaks with the frozen desktop cloud monitor.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_half_follow <directory>
Only the candle containing the native origin changes from a quarter to a half hour.
All later monitor calls use the original M15/H1/H4 prefixes and desk plan tests.
"""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys
from types import FunctionType

from . import after_m1 as chain
from . import capital as c
from . import chart_cloud as cloud
from . import mac_half_local as local
from . import observe as o
from . import peers as p


def scoped(fn, **names):
    """Keep the archived function and desk module intact, using a private binding."""
    assert set(names)<=fn.__globals__.keys()
    return FunctionType(fn.__code__,dict(fn.__globals__,**names),fn.__name__,fn.__defaults__,fn.__closure__)


def origin(row,start,bars,step):
    """Combine closed M15 bars over the native origin interval, never a partial bar."""
    left = row["origin"]
    assert step%o.QUARTER==0 and left%step==0 and left+step<=row["t"] and row["t"]%step==0
    i = (left-start-bars[0]["t"])//o.QUARTER
    n = step//o.QUARTER
    assert i>=0 and i+n<=len(bars)
    seq = bars[i:i+n]
    for j,r in enumerate(seq):
        assert start+r["t"]==left+j*o.QUARTER and r["end"]==r["t"]+o.QUARTER
    return min(u["l"] for u in seq) if row["side"]>0 else max(u["h"] for u in seq)


def context(row,start,feed):
    box,event = cloud.context(row,start,feed)
    _,_,q = cloud.clipped(feed,start,row["t"])
    event["origin"] = origin(row,start,q,local.mac.half.STEP)
    return box,event


def week(job):
    follow = scoped(cloud.follow,context=context)
    return scoped(cloud.week,follow=follow,x=chain)(job)


def summary(name,batches,source):
    group = [b for b in batches if b["period"]==name]
    watches = [v for b in group for v in b["watches"]]
    rows = [r for b in group for r in b["rows"]]
    expected = {k:v for k,v in cloud.depth.index(source,name).items() if v["model"].startswith("M3")}
    assert len(watches)==len(expected) and {w["event"] for w in watches}==expected.keys()
    assert all(expected[w["event"]]["t"]==w["t"] for w in watches)
    reviews = {w["event"]:w["stages"][-1]["t"] for w in watches if w["stages"][-1]["stage"]=="review"}
    assert len(reviews)==len(rows) and all(r["t"]==reviews[r["event"]]>expected[r["event"]]["t"] for r in rows)
    stages = cloud.trace.summarize(watches)
    stages.update(plans=dict(Counter(r.get("skip","eligible") for r in rows)),
                  arms={arm:cloud.trace.summarize([w for w in watches if w["arm"]==arm]) for arm in cloud.chart.ARMS},
                  clips=[b["prefix_check"] for b in group if b["prefix_check"]])
    print(name,stages["stages"],stages["plans"],len(stages["clips"]),flush=True)
    return stages


def run(data,worker):
    frozen = p.archive(p.REVIEWS,p.INPUTS["reviews"])
    assert all(frozen[k]==data[k] for k in ("symbols","first"))
    for path,digest in frozen["sources"].items():
        if path!="swift":
            assert o.sha(o.SOURCE/path)==digest
    schedule = scoped(cloud.schedule,x=chain)
    jobs = list(schedule(data))
    assert {b["period"] for b,_,_,_ in jobs}==chain.WINDOWS.keys()
    with ProcessPoolExecutor(max_workers=3) as pool:
        batches = []
        for i,b in enumerate(pool.map(worker,jobs),1):
            batches.append(b)
            if i%25==0:
                print(i,len(jobs),flush=True)
    result = {k:data[k] for k in ("symbols","first","native","period")}
    result.update(inputs=data["inputs"]+[p.INPUTS["reviews"]],windows=chain.WINDOWS,batches=batches,
                  sources={v.name:o.sha(v) for v in map(Path,[__file__,cloud.__file__,cloud.trace.__file__,
                           o.__file__,cloud.k.__file__,local.__file__,chain.__file__,cloud.depth.__file__])},
                  desk=frozen["sources"],shared=cloud.overlap(batches),
                  summary={n:summary(n,batches,data["batches"]) for n in chain.WINDOWS})
    return result


def main(root):
    out = root/"okx26-mac-half-follow.json.gz"
    if out.exists():
        raise FileExistsError(out)
    first,last = local.inputs()
    assert first["period"]=="m30"
    data = dict(first,batches=first["batches"]+last["batches"],inputs=[local.FEED,local.fixed.FEED])
    result = run(data,week)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

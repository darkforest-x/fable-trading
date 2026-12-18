"""Freeze the existing dual-local plus H4 candidate before testing two earlier half-years.

.venv/bin/python -m yoyo.research_workspace.spike_goal.early_history <directory>
Only the window changes. The native Mac adapters, NY calendar, warmup policy,
and first-quote eligibility must independently reproduce the archived source.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capacity
from . import capital as c
from . import chart_quarter as chart
from . import four_retest as four
from . import four_retest_capital as fc
from . import local_calendar as cal
from . import local_five as local
from . import local_four_stress as ref
from . import local_lower as ll
from . import local_quarter as q
from . import monday_reclaim as mon
from . import observe as o
from . import peers as p
from . import radar

WINDOWS = {"winter":(o.millis("2024-12-01"),o.millis("2025-06-01")),
           "summer":(o.millis("2025-06-01"),o.millis("2025-12-01"))}
LOCAL = ll.LOCAL["15m"][1]


def candidate(r):
    """Source, side and model come from the radar at the signal close."""
    return (r["arm"]==cal.ARM and r["side"]==1 and r["model"]!="M2-D" or
            r["arm"]=="V3" and r["model"] not in ("M2-D","M4-A"))


def schedule(fw,first):
    for name,(start,end) in WINDOWS.items():
        jobs = []
        for monday,fn in ((True,mon.schedule),(False,o.weeks)):
            for week,cut in fn(fw.week_window,start,end):
                at = week["start"]
                missing = sorted(set(first)-set(capacity.available(first,at)))
                jobs.append(dict(start=at,week=week["week"],monday=monday,cutoff=cut,period=name,
                                 expires=week["expires"],missing=missing))
        yield from sorted(jobs,key=lambda r:(r["start"],r["cutoff"]))


def native(build,root,body,archive,quarter_retests):
    root.mkdir()
    path = root/"main.swift"
    path.write_text(body)
    exe = radar.compile_native(build,root,depth=True,quarters=quarter_retests,bridge=path)
    assert o.sha(path)==archive["bridge"] and o.sha(root/"Source.swift")==archive["generated"]
    return exe


def collect(exes,fw,symbols,b,cut,clip=False):
    blob,expiry,n = radar.payload(fw,symbols,b,cut)
    assert expiry==b["expires"] and n==len(symbols)-len(b["missing"])
    args = []
    if b.get("monday"):
        blob = mon.strip_prices(blob)
        args.append("--monday")
    a = json.loads(subprocess.check_output([exes[0],*args,*(["--exhaustive"] if clip else [])],input=blob))
    h = json.loads(subprocess.check_output([exes[1],*args],input=blob))
    assert a["decisions"]==q.count(b,cut,len(symbols))
    assert h["decisions"]==n*len(four.h.window(b,cut))
    if clip:
        assert a["checks"]==2*a["decisions"]
    for r in a["rows"]:
        chart.check(r)
        assert r["arm"] in chart.ARMS[1:] and r["origin"]%o.QUARTER==0
    for r in h["rows"]:
        chart.check(r)
        assert r["origin"]%four.h.STEP==0 and r["t"]%four.h.STEP==0
    for r in h["early"]:
        four.checked(r)
    h4 = sorted(h["rows"]+h["early"],key=lambda r:(r["t"],r["event"]))
    assert not b.get("monday") or not any(r["arm"]=="V3" for r in h4)
    return dict(feed_sha=hashlib.sha256(blob).hexdigest(),m15=a["rows"],h4=h4,
                counts=[a["decisions"],h["decisions"],a["checks"]])


def main(root):
    out = root/"okx26-early-history.json.gz"
    if out.exists():
        raise FileExistsError(out)
    build,fw,paper = o.load_adapter()
    a,h = [p.archive(p.ROOT/f"exp-spike-{slug}-okx26-20261219-v1"/f"okx26-{slug}.json.gz",sha)
           for slug,sha in (("local-quarter",LOCAL),("four-retest",fc.FEED))]
    assert a["first"]==h["first"]==capacity.peers(fw,a["symbols"])
    assert a["symbols"]==h["symbols"] and a["minimum_stop"]==h["minimum_stop"]==paper.MIN_STOP_FRACTION
    jobs = list(schedule(fw,a["first"]))
    keys = [i for i,b in enumerate(jobs) if b["cutoff"]>b["start"]+2*p.DAY and not b["monday"]]
    clips = set(keys[::10])|{next(i for i,b in enumerate(jobs) if b["monday"])}
    result = dict(windows=WINDOWS,first=a["first"],symbols=a["symbols"],minimum_stop=a["minimum_stop"],
                  inputs=[LOCAL,fc.FEED,ref.DIGEST],native=[a["native"],h["native"]],batches=[],
                  sources={v.name:o.sha(v) for v in map(Path,[__file__,radar.__file__,capacity.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exes = (native(build,Path(tmp)/"local",local.source("m15"),a["native"],False),
                native(build,Path(tmp)/"four",four.source(),h["native"],True))
        checks = []
        for left,right in zip(a["batches"][:3],h["batches"][:3]):
            rec = collect(exes,fw,a["symbols"],left,left["cutoff"])
            assert rec["feed_sha"]==left["feed_sha"]==right["feed_sha"]
            for arm,b in (("m15",left),("h4",right)):
                assert rec[arm]==[four.trim(r) for r in b["rows"]]
            checks.append(rec["counts"])
        print("archived clocks",checks,flush=True)
        result["checks"] = checks
        def job(item):
            j,b = item
            rec = collect(exes,fw,a["symbols"],b,b["cutoff"])
            if j in clips:
                at = min(b["cutoff"],b["start"]+(43 if b["monday"] else 199)*o.QUARTER)
                clip = collect(exes,fw,a["symbols"],b,at,True)
                for k in ("m15","h4"):
                    assert clip[k]==[r for r in rec[k] if r["t"]<=at]
                rec.update(prefix_check=at,clip_sha=clip["feed_sha"],direct_checks=clip["counts"][2])
            left,right = rec.pop("m15"),rec.pop("h4")
            rows = [r for r in left if r["arm"]==cal.ARM]+[r for r in right if r["arm"]=="V3"]
            rows.sort(key=lambda r:(r["t"],r["event"]))
            return dict(b,**rec,rows=rows)
        with ThreadPoolExecutor(max_workers=3) as pool:
            for i,b in enumerate(pool.map(job,enumerate(jobs)),1):
                result["batches"].append(b)
                if i%15==0:
                    print(i,len(jobs),flush=True)
    radar.decisions(result["batches"],fw,paper.MIN_STOP_FRACTION,WINDOWS)
    for name in WINDOWS:
        plans = [r for b in result["batches"] if b["period"]==name for r in b["rows"]
                 if "levels" in r and candidate(r)]
        assert len(plans)==len({r["event"] for r in plans})
        print(name,len(plans),Counter(r["arm"] for r in plans),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

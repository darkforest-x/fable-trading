"""Replay standard H1 V4 structures on M15 for two earlier disjoint half-years.

.venv/bin/python -m yoyo.research_workspace.spike_goal.early_single <directory>
Input packets must match the prior early-history study. The original Monday
price stripping, closed-bar eligibility and first observation are unchanged.
"""
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import chart_demand as chart
from . import chart_quarter as check
from . import early_week as e
from . import local_lower as ll
from . import monday_reclaim as mon
from . import observe as o
from . import peers as p
from . import radar

WEEK = p.ROOT/"exp-spike-early-week-okx26-20261219-v1"/"okx26-early-week.json.gz"
SHA = "0e47ffde53f7bdbad6d7114717a52291531e97105e911e795fe7387fd44dca4d"


def scan(exe,fw,symbols,b,short=False):
    cut = b["prefix_check" if short else "cutoff"]
    data,expiry,n = radar.payload(fw,symbols,b,cut)
    command = [exe]
    if b.get("monday"):
        data = mon.strip_prices(data)
        command.append("--monday")
    if short:
        command.append("--exhaustive")
    assert expiry==b["expires"] and hashlib.sha256(data).hexdigest()==b["clip_sha" if short else "feed_sha"]
    record = json.loads(subprocess.check_output(command,input=data))
    start = b["start"]+(0 if b.get("monday") else p.DAY)
    assert record["decisions"]==n*((cut-start)//o.QUARTER)
    for r in record["rows"]:
        assert start<r["t"]<=cut and (not b.get("monday") or r["arm"]!="V3")
        check.check(r)
    return {k:record[k] for k in ("rows","decisions","evaluated")}


def compare(rows,expected,cut):
    """Pre-quote events for both structural modes and V3 up to this decision clock."""
    def key(r):
        return r["t"],r["event"]
    a = [r for r in rows if r["t"]<=cut]
    b = [e.wf.f.trim(r) for r in expected if r["t"]<=cut]
    assert sorted(a,key=key)==sorted(b,key=key)
    return len(b)


def main(root):
    out = root/"okx26-early-single.json.gz"
    if out.exists():
        raise FileExistsError(out)
    template = p.archive(e.EARLY/"okx26-early-history.json.gz",e.SOURCE)
    weekly = p.archive(WEEK,SHA)
    fixed = chart.merge(p.archive(chart.cf.BASE/"okx26-chart-monday.json.gz",chart.cm.FEED),
                        p.archive(chart.mk.BASE/"okx26-chart-btc.json.gz",chart.bc.FEED))
    expected = p.archive(*ll.FIXED["15m"])
    result = {k:template[k] for k in ("windows","symbols","first","minimum_stop")}
    result.update(inputs=[e.SOURCE,SHA,chart.cm.FEED,chart.bc.FEED,ll.FIXED["15m"][1]],batches=[],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,radar.__file__,chart.__file__,
                           e.__file__,e.wf.__file__,check.__file__,mon.__file__])})
    build,fw,paper = o.load_adapter()
    assert result["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert all(template[k]==fixed[k]==weekly[k]==expected[k] for k in ("symbols","first","minimum_stop"))
    baseline = {b["feed_sha"]:b["m15"] for b in weekly["batches"]}
    jobs = [{k:v for k,v in b.items() if k not in ("rows","counts")} for b in template["batches"]]
    assert set(baseline)=={b["feed_sha"] for b in jobs if not b["monday"]}
    assert len(jobs)==len({b["feed_sha"] for b in jobs})
    caches = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"main.swift"
        path.write_text(chart.source())
        exe = radar.compile_native(build,Path(tmp),depth=True,bridge=path)
        result["native"] = dict(bridge=o.sha(path),generated=o.sha(Path(tmp)/"Source.swift"),engines=radar.ENGINES,
                                desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        assert result["native"]["generated"]==expected["native"]["generated"]
        samples = fixed["batches"][:3]
        assert {bool(b.get("monday")) for b in samples}=={False,True}
        result["parity"] = [compare(scan(exe,fw,result["symbols"],b)["rows"],b["rows"],b["cutoff"]) for b in samples]
        print("prior parity",result["parity"],flush=True)
        digest = hashlib.sha256(c.pack([result["native"],result["sources"],result["inputs"]])).hexdigest()
        def job(b):
            cache = root/(".single-"+digest+"-"+b["feed_sha"]+".json.gz")
            if not cache.exists():
                value = scan(exe,fw,result["symbols"],b)
                if b.get("prefix_check"):
                    clip = scan(exe,fw,result["symbols"],b,True)
                    assert clip["rows"]==[r for r in value["rows"] if r["t"]<=b["prefix_check"]]
                    value["clipped"] = len(clip["rows"])
                rows = [r for r in value["rows"] if r["arm"]=="V3"]
                value["verified"] = e.wf.verify(rows,baseline.get(b["feed_sha"],[]),b["cutoff"])
                with cache.open("xb") as stream:
                    stream.write(c.pack(value))
            return cache
        with ThreadPoolExecutor(max_workers=3) as pool:
            for b,cache in zip(jobs,pool.map(job,jobs)):
                with gzip.open(cache) as stream:
                    result["batches"].append(dict(b,**json.load(stream)))
                caches.append(cache)
                if len(caches)%15==0:
                    print(len(caches),len(jobs),flush=True)
    radar.decisions(result["batches"],fw,paper.MIN_STOP_FRACTION,e.history.WINDOWS)
    for name in e.history.WINDOWS:
        packets = [b for b in result["batches"] if b["period"]==name]
        print(name,len(packets),sum(b["decisions"] for b in packets),sum(b["verified"] for b in packets),
              sum("clipped" in b for b in packets),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))

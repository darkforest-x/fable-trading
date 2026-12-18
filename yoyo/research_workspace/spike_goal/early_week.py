"""Replay both original native V3 clocks on the prior two half-year slices.

.venv/bin/python -m yoyo.research_workspace.spike_goal.early_week <directory>
Use the previous NY calendar, the same warmup and the archived M15 payloads.
Both clocks run on closed inputs. Orders are qualified per clock separately.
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
from . import early_history as history
from . import observe as o
from . import peers as p
from . import radar
from . import week_first as first
from . import week_five as wf

EARLY = p.ROOT/"exp-spike-early-history-okx26-20261219-v1"
SOURCE = "1652d330f08e6f4b6e7b83edc735881e8112b2ea61b01db3231ea75b5f3a102d"
RATES = "9b3f1161305e89d3b46895fd6893475f2f4dadc2a9b8063b2b7b46f99520d8ba"
LEDGER = "e181a2f5616827acab374652f86958029ccc70288130b94747e5a5c5e8ec5179"
CLOCKS = ("m15","m5")


def cutoffs(b,end,clip):
    at = b["prefix_check" if clip else "cutoff"]
    limit = min(end,b["expires"])
    until = at if clip else limit-o.FIVE
    assert not b.get("monday") and b["cutoff"]==limit-o.QUARTER
    assert b["start"]+p.DAY<at<=until<limit and at//radar.HOUR==until//radar.HOUR
    return at,until


def scan(exe,fw,symbols,b,end,clip=False):
    at,until = cutoffs(b,end,clip)
    raw,expiry,n = radar.payload(fw,symbols,b,at)
    assert expiry==b["expires"] and hashlib.sha256(raw).hexdigest()==b["clip_sha" if clip else "feed_sha"]
    message = json.loads(raw)
    message["cut"] = until//1000
    for symbol,entry in message["book"].items():
        with fw.connect(o.RUNTIME,symbol) as db:
            bars = fw._read(db,symbol,"5m",o.FIVE,b["start"]-5*p.DAY,until)
        entry["bars"] = wf.five.constituents(fw,bars,entry["q"])
    blob = json.dumps(message,allow_nan=False,separators=(",",":")).encode()
    value = json.loads(subprocess.check_output([exe],input=blob))
    start = b["start"]+p.DAY
    assert value["decisions"]==n*((until-start)//o.FIVE) and value["quarters"]==n*((until-start)//o.QUARTER)
    for key,step in (("rows",o.FIVE),("reference",o.QUARTER)):
        for r in value[key]:
            assert r["arm"]=="V3" and start<r["t"]<=until and r["t"]%step==r["origin"]%step==0
            assert r["origin"]<r["t"] and r.get("msb",0)<=r["t"]
            if "plan_time" in r:
                assert r["plan_time"]+step<=r["t"]
    return dict(m5=value["rows"],m15=value["reference"],until=until,dual_sha=hashlib.sha256(blob).hexdigest(),
                decisions=value["decisions"],quarters=value["quarters"])


def parity(exe,fw,symbols,original):
    _,_,older = wf.inputs()
    b = original["batches"][0]
    r = scan(exe,fw,symbols,b,wf.x.WINDOWS[b["period"]][1])
    assert r["dual_sha"]==b["dual_sha"] and r["m5"]==[wf.f.trim(t) for t in b["rows"]]
    return [len(r["m5"]),wf.verify(r["m15"],older[b["feed_sha"]],r["until"])]


def main(root):
    out = root/"okx26-early-week.json.gz"
    if out.exists():
        raise FileExistsError(out)
    baseline = p.archive(EARLY/"okx26-early-history.json.gz",SOURCE)
    original = p.archive(first.INPUT.with_name("okx26-week-five.json.gz"),first.SIGNALS)
    build,fw,paper = o.load_adapter()
    assert baseline["minimum_stop"]==original["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert all(baseline[k]==original[k] for k in ("symbols","first"))
    assert o.sha(wf.mac.TAB)==wf.mac.TAB_SHA
    tasks = [{k:v for k,v in b.items() if k not in ("rows","counts")} for b in baseline["batches"] if not b["monday"]]
    assert len({b["feed_sha"] for b in tasks})==len(tasks)
    result = {k:baseline[k] for k in ("windows","symbols","first","minimum_stop")}
    result.update(native=original["native"],inputs=[SOURCE,first.SIGNALS],batches=[],
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,wf.__file__,radar.__file__,history.__file__])})
    fingerprint = hashlib.sha256(c.pack([result["native"],result["sources"],result["inputs"]])).hexdigest()
    caches = []
    with tempfile.TemporaryDirectory() as tmp:
        exe = history.native(build,Path(tmp)/"v3",wf.source(),original["native"],False)
        result["archived_rows"] = parity(exe,fw,result["symbols"],original)
        print("prior replay",result["archived_rows"],flush=True)
        def job(b):
            path = root/(".clock-"+fingerprint+"-"+b["feed_sha"]+".json.gz")
            if not path.exists():
                end = history.WINDOWS[b["period"]][1]
                record = scan(exe,fw,result["symbols"],b,end)
                if b.get("prefix_check"):
                    clip = scan(exe,fw,result["symbols"],b,end,True)
                    for key in CLOCKS:
                        assert clip[key]==[r for r in record[key] if r["t"]<=clip["until"]]
                    record["clip_dual"] = clip["dual_sha"]
                with path.open("xb") as stream:
                    stream.write(c.pack(record))
            return path
        with ThreadPoolExecutor(max_workers=3) as pool:
            for b,cache in zip(tasks,pool.map(job,tasks)):
                with gzip.open(cache) as stream:
                    result["batches"].append(dict(b,**json.load(stream)))
                caches.append(cache)
                if len(caches)%5==0:
                    print(len(caches),len(tasks),flush=True)
    for key in CLOCKS:
        groups = [dict(b,rows=b[key]) for b in result["batches"]]
        radar.decisions(groups,fw,paper.MIN_STOP_FRACTION,history.WINDOWS)
        for name in history.WINDOWS:
            rows = [r for b in groups if b["period"]==name for r in b["rows"] if "levels" in r]
            print(key,name,len(rows),len({r["event"] for r in rows}),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))

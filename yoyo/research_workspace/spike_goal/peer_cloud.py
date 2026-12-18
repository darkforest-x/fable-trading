"""Capture M3 appearance and disappearance at every complete M15 clock.

.venv/bin/python -m yoyo.research_workspace.spike_goal.peer_cloud <directory>
No price from a forming bar is consulted. The full first-alert log must
match the archived Mac bridge, including any non-M3 signals at lower ranks.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import early_week as early
from . import observe as o
from . import peers as p
from . import radar
from . import week_first as first
from . import week_five as wf

BRIDGE = radar.BRIDGE.with_name("peer_cloud.swift.inc")
PREVIOUS = p.ROOT/"exp-spike-early-week-okx26-20261219-v1"
SHA = "0e47ffde53f7bdbad6d7114717a52291531e97105e911e795fe7387fd44dca4d"


def source():
    return radar.BRIDGE.read_text().partition("let msg = try JSONDecoder()")[0]+BRIDGE.read_text()


def decision(b,symbol,at):
    """At a decision use only the most recently closed M15 cell, dropping the signal symbol."""
    ready = b["start"]+p.DAY
    assert ready<at<b["expires"] and at%o.FIVE==0 and symbol in b["states"]
    pos = (at-ready)//o.QUARTER-1
    assert pos>=-1
    if pos<0:
        return dict(clock=None,up=0,down=0,self_vote=".",peers=len(b["states"])-1)
    clock = ready+(pos+1)*o.QUARTER
    assert clock<=at<clock+o.QUARTER and clock<=b["cutoff"]
    others = [v[pos] for k,v in b["states"].items() if k!=symbol]
    return dict(clock=clock,up=others.count("+"),down=others.count("-"),
                self_vote=b["states"][symbol][pos],peers=len(others))


def scan(exe,fw,symbols,b,prior,short=False):
    at = b["prefix_check" if short else "cutoff"]
    raw,expiry,n = radar.payload(fw,symbols,b,at)
    assert hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    assert expiry==b["expires"] and not b.get("monday")
    rec = json.loads(subprocess.check_output([exe],input=raw))
    states = rec["states"]
    size = (at-b["start"]-p.DAY)//o.QUARTER
    assert len(states)==n and set(states)==set(symbols)-set(b["missing"])
    assert size>0 and all(len(v)==size and set(v)<=set("+-.") for v in states.values())
    total = wf.verify(rec["rows"],prior,at)
    return dict(states=states,verified=total,clocks=n*size)


def main(root):
    out = root/"okx26-peer-cloud.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(PREVIOUS/"okx26-early-week.json.gz",SHA)
    latest = p.archive(first.INPUT.with_name("okx26-week-five.json.gz"),first.SIGNALS)
    _,_,reference = wf.inputs()
    assert latest["symbols"]==old["symbols"] and latest["first"]==old["first"]
    jobs = {}
    windows = {}
    for b in old["batches"]+latest["batches"]:
        key = b["feed_sha"]
        jobs.setdefault(key,b)
        if b["period"] in early.history.WINDOWS:
            reference[key] = b["m15"]
        assert key in reference
        windows.setdefault(b["period"],{})[b["week"]] = key
    build,fw,_ = o.load_adapter()
    result = dict(inputs=[SHA,first.SIGNALS,wf.cm.FEED,wf.bc.FEED],windows=windows,packets={},
                  sources={v.name:o.sha(v) for v in map(Path,[__file__,BRIDGE,radar.__file__,wf.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"main.swift"
        path.write_text(source())
        exe = radar.compile_native(build,Path(tmp),depth=True,bridge=path)
        result["native"] = dict(bridge=o.sha(path),generated=o.sha(Path(tmp)/"Source.swift"),
                                engines=radar.ENGINES,desk=o.DESK,
                                swift=subprocess.check_output(["swiftc","--version"],text=True))
        def job(b):
            rows = reference[b["feed_sha"]]
            item = scan(exe,fw,latest["symbols"],b,rows)
            if b.get("prefix_check"):
                clip = scan(exe,fw,latest["symbols"],b,rows,True)
                for s,v in clip["states"].items():
                    assert item["states"][s][:len(v)]==v
                item.update(clipped=clip["clocks"],prefix=b["prefix_check"])
            return dict(item,**{k:b[k] for k in ("start","expires","cutoff","week")})
        with ThreadPoolExecutor(max_workers=3) as pool:
            for key,item in zip(jobs,pool.map(job,jobs.values())):
                result["packets"][key] = item
                if len(result["packets"])%15==0:
                    print(len(result["packets"]),len(jobs),flush=True)
    records = result["packets"].values()
    print(len(jobs),sum(v["verified"] for v in records),sum(v["clocks"] for v in records),
          sum(v.get("clipped",0) for v in records),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

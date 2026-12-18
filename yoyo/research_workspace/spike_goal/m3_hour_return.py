"""Recheck vetoed weekly M1 at the next closed hour on the native M15 clock.

.venv/bin/python -m yoyo.research_workspace.spike_goal.m3_hour_return <directory>
M3 opposition uses the visible weekly break and completed H1, including
pre-window observations. An earlier M1 retest never gets a new clock.
"""
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import early_mac as early
from . import local_boxes_capital as lb
from . import observe as o
from . import opposing_cloud as old
from . import peers as p
from . import radar

BASE = p.ROOT/"exp-spike-opposing-cloud-okx26-20261219-v1"/"okx26-opposing-cloud.json.gz"
SHA = "c2172ccc6bb69db94af589b56b87cf9b35abba17049052f9027bac869c5773f4"


def source():
    """Only change what is logged. The Mac evaluator runs on the same closed inputs."""
    body = early.s.chart.source()
    for a,b in [("let book: [String: Bars]","let book: [String: Bars]\n    let queries: [String:Set<Int>]"),
                ("        decisions += 1","        guard msg.queries[sym]?.contains(Int(at)) == true else { continue }\n        decisions += 1"),
                ("seen.insert(id)","seen.insert(id + String(Int(cut)))")]:
        assert body.count(a)==1
        body = body.replace(a,b)
    return body


def visible(r,rows,box,stamp,price):
    """Use no M3 record beyond the original M1 decision. Last closed H1 may predate the break."""
    edges = [dict(event=t["event"],t=t["t"],side=t["side"],edge=box["low" if t["side"]<0 else "high"])
             for t in rows if t["t"]<=r["t"] and t["symbol"]==r["symbol"] and t["week"]==r["week"]]
    assert stamp==r["t"]//radar.HOUR*radar.HOUR
    import numpy as np
    return old.decide(r,edges,[price],np.array([stamp]))


def next_check(r):
    at = (r["t"]//radar.HOUR+1)*radar.HOUR
    if at-r["plan_time"]>radar.HOUR:
        return None,"stale"
    if at+o.FIVE>=r["expires"]:
        return None,"expiry"
    return at,None


def query(exe,raw,requested):
    packet = json.loads(raw)
    packet["queries"] = {s:sorted({t//1000 for t in stamps}) for s,stamps in requested.items()}
    rec = json.loads(subprocess.check_output([exe],input=json.dumps(packet,allow_nan=False).encode()))
    assert rec["decisions"]==sum(map(len,packet["queries"].values()))
    rows = [r for r in rec["rows"] if r["arm"]=="V3"]
    return {(r["event"],r["t"]):r for r in rows}


def packet(exe,fw,symbols,b,minimum,baseline):
    raw,expires,_ = radar.payload(fw,symbols,b,b["cutoff"])
    assert expires==b["expires"] and hashlib.sha256(raw).hexdigest()==b["feed_sha"]
    data = json.loads(raw)["book"]
    alerts = [r for r in b["rows"] if r["arm"]=="V3" and r["model"] in ("M3-A","M3-B")]
    records,plans,requests,opens,verified = {},{},defaultdict(set),[],0
    for r in b["rows"]:
        if r["arm"]!="V3" or "levels" not in r or not r["model"].startswith("M1-"):
            continue
        k,s = r["event"],r["symbol"]
        at = r["t"]//radar.HOUR*radar.HOUR
        with fw.connect(o.RUNTIME,s) as db:
            candle, = fw._read(db,s,"5m",o.FIVE,at-o.FIVE,at)
        assert candle[0]==at-o.FIVE
        v = visible(r,alerts,data[s],at,candle[4])
        if baseline is not None and s!="BTC-USDT-SWAP":
            assert v==baseline[k],(k,v,baseline[k])
            verified += 1
        records[k] = dict(v,signal=r["t"],original=r["entry_time"],ready=r["plan_time"])
        if not v["skip"]:
            continue
        requests[s].add(r["t"])
        check,reason = next_check(r)
        records[k].update(check=check,reason=reason)
        plans[k] = r
        if check is not None:
            assert r["entry_time"]<check<=b["cutoff"]
            requests[s].add(check)
    clips = 0
    if requests:
        seen = query(exe,raw,requests)
        if b.get("prefix_check"):
            at = b["prefix_check"]
            frozen = {s:[v for v in times if v<=at] for s,times in requests.items()}
            if any(frozen.values()):
                clip,_,_ = radar.payload(fw,symbols,b,at)
                assert hashlib.sha256(clip).hexdigest()==b["clip_sha"]
                prefix = query(exe,clip,frozen)
                assert prefix=={k:r for k,r in seen.items() if k[1]<=at}
                clips = sum(map(len,frozen.values()))
        for k,r in plans.items():
            assert early.s.e.wf.f.trim(r)==seen[k,r["t"]]
            rec = records[k]
            at = rec["check"]
            if at is None:
                continue
            with fw.connect(o.RUNTIME,r["symbol"]) as db:
                rows = fw._read(db,r["symbol"],"5m",o.FIVE,r["t"],at+o.FIVE)
            assert len(rows)==(at-r["t"])//o.FIVE+1 and rows[-1][0]==at
            close = rows[-2][4]
            rec.update(recheck_close=close)
            t = seen.get((k,at))
            if r["side"]*(close-rec["source"]["edge"])<0:
                rec["reason"] = "not_reclaimed"
            elif t is None or any(t.get(f)!=r[f] for f in ("plan_time","side","stop","mid","target")):
                rec["reason"] = "inactive_or_changed"
            else:
                assert close==t["close"] and t["t"]==at
                updated = dict(t,week=r["week"],expires=r["expires"])
                why = radar.reason(updated,minimum)
                if why:
                    rec["reason"] = why
                    continue
                new = radar.levels(updated,rows[-1][4],minimum)
                if new is None:
                    rec["reason"] = "quote"
                    continue
                rec["reason"] = "reopened"
                opens.append(dict(updated,entry_time=at+o.FIVE,entry=rows[-1][4],levels=new))
    return dict(period=b["period"],week=b["week"],feed_sha=b["feed_sha"],rows=opens,
                decisions=records,verified=verified,queries=sum(map(len,requests.values())),clips=clips)


def main(root):
    out = root/"okx26-m3-hour-return.json.gz"
    if out.exists():
        raise FileExistsError(out)
    a = p.archive(early.FOLDER/"okx26-early-single.json.gz",early.FEED)
    b = p.archive(*early.s.ll.FIXED["15m"])
    ref = p.archive(BASE,SHA)
    build,fw,paper = o.load_adapter()
    assert all(a[k]==b[k] for k in ("first","symbols","minimum_stop"))
    assert a["minimum_stop"]==paper.MIN_STOP_FRACTION
    jobs = [t for t in a["batches"]+b["batches"] if not t.get("monday")]
    result = dict(inputs=[early.FEED,early.s.ll.FIXED["15m"][1],SHA],windows=chain.WINDOWS,
                  sources={q.name:o.sha(q) for q in map(Path,[__file__,old.__file__,radar.__file__,lb.__file__])},
                  first=a["first"],symbols=a["symbols"],minimum_stop=a["minimum_stop"])
    with tempfile.TemporaryDirectory() as tmp:
        bridge = Path(tmp)/"main.swift"
        bridge.write_text(source())
        exe = radar.compile_native(build,Path(tmp),depth=True,bridge=bridge)
        result["native"] = dict(bridge=o.sha(bridge),generated=o.sha(Path(tmp)/"Source.swift"),engines=radar.ENGINES,
                                swift=subprocess.check_output(["swiftc","--version"],text=True))
        assert result["native"]["generated"]==a["native"]["generated"]
        def job(packet_info):
            before = ref["periods"].get(packet_info["period"],{}).get("decisions")
            return packet(exe,fw,a["symbols"],packet_info,a["minimum_stop"],before)
        with ThreadPoolExecutor(max_workers=3) as pool:
            result["batches"] = list(pool.map(job,jobs))
    result,excluded = lb.executable(result)
    result["excluded"] = excluded
    for name in result["windows"]:
        blocks = [v for v in result["batches"] if v["period"]==name]
        counts = Counter(r["reason"] for b in blocks for r in b["decisions"].values() if r["skip"])
        print(name,len(blocks),sum(b["verified"] for b in blocks),sum(b["clips"] for b in blocks),
              sum(len(b["rows"]) for b in blocks),counts,flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

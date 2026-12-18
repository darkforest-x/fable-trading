"""Observe the desk M4-A Demand follow-up on archived desktop breakouts.

.venv/bin/python -m yoyo.research_workspace.spike_goal.four_demand <directory>
Query only original symbol/close pairs. Reproduce every seed from the pinned
Swift prefix before revealing future quarters. The historical HL is not a fill.
"""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from .. import playbook_follow as follow
from . import capital as c
from . import depth
from . import four_hour as h
from . import four_range as fr
from . import four_retest as f
from . import four_retest_capital as fc
from . import monday_reclaim as m
from . import observe as o
from . import peers as p
from . import radar
from . import recent as u
from . import reclaim as x

FOLLOW = "08fdebbb330eb872fc2f119237eb2d1cbf4cbf22ec9287a979b5d4204bbeb3f0"


def instrument(body):
    """Add a read-only probe to the temporary observer after native ranking."""
    for marker, replacement in [
        ("let book: [String: Bars]", "let book: [String: Bars]\n    let queries: [String: Set<Int>]"),
        ("        decisions += 1", """        guard msg.queries[sym]?.contains(Int(at)) == true else { continue }
        decisions += 1"""),
        ("        rows.append(row)", """        if a.kind == .m4a, r.tradePlan != nil {
            precondition(a.zoneLow! == a.retestExtremePrice! && a.zoneLow! > a.originPrice)
            row["demand"] = [a.zoneLow!, a.zoneHigh!, a.msbPrice!]
        }
        rows.append(row)""")]:
        assert body.count(marker)==1
        body = body.replace(marker,replacement)
    return body


def seed(row,minimum):
    return (row["model"]=="M4-A" and row.get("skip") not in ("repeat","outside_period")
            and radar.reason(row,minimum) is None)


def probe(exe,fw,symbols,b,wanted,short=False):
    at = b["prefix_check" if short else "cutoff"]
    raw,expiry,_ = radar.payload(fw,symbols,b,at)
    args = [exe]
    if b.get("monday"):
        raw = m.strip_prices(raw)
        args.append("--monday")
    assert expiry==b["expires"] and hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    msg = json.loads(raw)
    qs = defaultdict(set)
    for r in wanted.values():
        qs[r["symbol"]].add(r["t"]//1000)
    msg["queries"] = {s:sorted(v) for s,v in qs.items()}
    result = json.loads(subprocess.check_output(args,input=json.dumps(msg,allow_nan=False).encode()))
    assert result["decisions"]==sum(map(len,qs.values()))
    out = {}
    for row in result["rows"]:
        k = row["event"]
        if k in wanted:
            low,high,neck = row.pop("demand")
            assert row==f.trim(wanted[k]) and k not in out
            assert row["side"]==1 and low*0.9985==row["stop"] and low<=high<=neck<row["close"]
            out[k] = [low,high,neck]
    assert out.keys()==wanted.keys()
    return out


def observe(feed,body,build,fw):
    unique = {}
    for b in feed["batches"]:
        for r in b["rows"]:
            if not seed(r,feed["minimum_stop"]):
                continue
            _,wanted = unique.setdefault(b["feed_sha"],(b,{}))
            old = wanted.setdefault(r["event"],r)
            assert f.trim(old)==f.trim(r)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        path = root/"main.swift"
        path.write_text(instrument(body))
        exe = radar.compile_native(build,root,depth=True,bridge=path)
        meta = dict(bridge=o.sha(path),generated=o.sha(root/"Source.swift"),engines=radar.ENGINES,
                    desk=o.DESK,follow=FOLLOW,swift=subprocess.check_output(["swiftc","--version"],text=True))
        def job(pair):
            b,wanted = pair
            result = probe(exe,fw,feed["symbols"],b,wanted)
            clip = {k:r for k,r in wanted.items() if r["t"]<=(b.get("prefix_check") or 0)}
            if clip:
                assert probe(exe,fw,feed["symbols"],b,clip,True)=={k:result[k] for k in clip}
            return result,len(clip)
        zones,clips = {},0
        with ThreadPoolExecutor(max_workers=3) as pool:
            for key,(rows,n) in zip(unique,pool.map(job,unique.values())):
                zones[key] = rows
                clips += n
                if len(zones)%20==0:
                    print(len(zones),len(unique),flush=True)
    meta.update(packets=len(zones),reproduced=sum(map(len,zones.values())),clipped=clips)
    print(meta["reproduced"],"seeds",clips,"clipped",flush=True)
    return zones,meta


def decision(r,zone,quarters):
    low,high,neck = zone
    watch = follow.Setup(r["event"],"M4-A",1,r["t"],high,low,r["target"],pivot=neck)
    touch = None
    last = r["t"]
    for bar in quarters:
        t = bar["end"]
        assert t==last+o.QUARTER and t<r["expires"]
        last = t
        if bar["l"]<=high and touch is None:
            touch = t
        actions = watch.follow([],[],[bar])
        if actions:
            action, = actions
            assert action["stage"] in ("review","cancel")
            return dict(at=t,touch=touch,status=action["stage"],reason=action["reason"],price=bar["c"])
    return dict(at=last,touch=touch,status="expired")


def shifted(r,zone,fw,minimum):
    event = dict(f.trim(r),week=r["week"],expires=r["expires"],trigger=r["t"],demand=zone)
    start,end = r["t"],r["expires"]-o.QUARTER
    assert start<=end and start%o.QUARTER==end%o.QUARTER==0
    with fw.connect(o.RUNTIME,r["symbol"]) as db:
        rows = fw._read(db,r["symbol"],"5m",o.FIVE,start,end)
        quarters = [dict(end=b["time"]+o.QUARTER,o=b["open"],h=b["high"],l=b["low"],c=b["close"])
                    for b in fw.aggregate_5m_candles(rows,3)]
        assert len(quarters)*o.QUARTER==end-start
        result = decision(r,zone,quarters)
        last = result["at"]
        assert result==decision(r,zone,quarters[:(last-start)//o.QUARTER])
        event["watch"] = result
        event["watch_sha"] = hashlib.sha256(json.dumps(rows[:(last-start)//o.FIVE]).encode()).hexdigest()
        if result["status"]!="review":
            return dict(event,skip=result.get("reason","expired"))
        event.update(t=last,close=result["price"])
        if radar.levels(event,event["close"],minimum) is None:
            return dict(event,skip="insufficient_room")
        prior,nxt = fw._read(db,r["symbol"],"5m",o.FIVE,last-o.FIVE,last+o.FIVE)
        assert last+o.FIVE<r["expires"] and prior[4]==event["close"] and nxt[0]==last
        event.update(entry_time=last+o.FIVE,entry=nxt[4])
        plan = radar.levels(event,nxt[4],minimum)
        return dict(event,levels=plan) if plan else dict(event,skip="next_quote/insufficient_room")


def overlap(batches):
    before = {k:r for k,r in depth.index(batches,"primary").items() if r["t"]>=u.START and "levels" in r}
    after = {k:r for k,r in depth.index(batches,"recent").items() if r["t"]<u.SPLIT and "levels" in r}
    extended = []
    for k in before.keys()|after.keys():
        a,b = before.get(k),after.get(k)
        if a==b:
            continue
        if b is None:
            assert a["trigger"]<u.START<=a["t"]
        else:
            assert a and a["expires"]==u.SPLIT<b["expires"] and dict(a,expires=b["expires"])==b
        extended.append(k)
    return dict(shared=len(before.keys()&after.keys()),extended=sorted(extended))


def extract(feed,digest,body):
    build,fw,paper = o.load_adapter()
    assert o.sha(Path(follow.__file__))==FOLLOW and feed["minimum_stop"]==paper.MIN_STOP_FRACTION
    zones,meta = observe(feed,body,build,fw)
    batches = []
    for b in feed["batches"]:
        rows = [shifted(r,zones[b["feed_sha"]][r["event"]],fw,feed["minimum_stop"])
                if seed(r,feed["minimum_stop"]) else r for r in b["rows"]]
        batches.append(dict(b,rows=rows))
    stats = overlap(batches)
    for name in x.WINDOWS:
        items = depth.index(batches,name)
        print(name,Counter(r.get("skip","eligible") for r in items.values() if "watch" in r),flush=True)
    return dict(batches=batches,native=meta,validation=stats,windows=x.WINDOWS,symbols=feed["symbols"],
                first=feed["first"],minimum_stop=feed["minimum_stop"],input=digest)


def main(root):
    out = root/"okx26-four-demand.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(fr.BASE/"okx26-four-retest.json.gz",fc.FEED)
    data = extract(feed,fc.FEED,h.source())
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

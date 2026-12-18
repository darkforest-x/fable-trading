"""Follow archived native chart contexts with the unmodified desk cloud tracker.

.venv/bin/python -m yoyo.research_workspace.spike_goal.chart_cloud <directory>
Use the first visible M3 radar, its original neckline and only subsequently
closed bars. No order matching, new parameter, model fitting or server access.
"""
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from . import capacity as k
from . import capital as c
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import depth
from . import monday_reclaim as mon
from . import observe as o
from . import peers as p
from . import reclaim as x
from . import trace

BASE = p.ROOT/"exp-spike-chart-monday-okx26-20261219-v1"
CAPITAL = "bfdc7e267e462a7b4aa412451f2c3ac97c12c8ec4905e635e95d271909afbe6c"


def levels(row, start, feed, h):
    """StructureRange.id is highTime/lowTime in seconds. Both H1 pivots must be closed."""
    if row["arm"] == "V3":
        assert row["t"] >= start+p.DAY+o.QUARTER
        return feed.levels
    assert row["arm"] in chart.ARMS[1:]
    _,_,a,b,_,_ = row["event"].split("/")
    pivots = {start+r["t"]:r for r in h}
    high = pivots[int(float(a)*1000)]
    low = pivots[int(float(b)*1000)]
    assert max(high["end"],low["end"])+start <= row["t"]
    top,bottom = high["h"],low["l"]
    assert top > bottom > 0
    d = 0.618*(top-bottom)
    return dict(low=bottom,high=top,mid=(top+bottom)/2,l1618=bottom-d,u1618=top+d)


def clipped(feed, start, at):
    """Prefix has contiguous bars with end offsets. Never expose an unfinished H1 or H4."""
    out = []
    for series,step in zip(feed.series,(4*k.H,k.H,o.QUARTER)):
        end = at//step*step-start
        count = (end-series[0]["end"])//step+1
        assert 0 < count <= len(series) and series[count-1]["end"] == end
        out.append(series[:count])
    return tuple(out)


def context(row,start,feed):
    at,side = row["t"],row["side"]
    _,h,q = clipped(feed,start,at)
    box = levels(row,start,feed,h)
    edge = box["high" if side > 0 else "low"]
    assert row["skip"] == "no_plan" and row["msb"] <= at and not row["recovery"]
    assert row["model"] == ("M3-A" if side>0 else "M3-B")
    assert row["close"] == q[-1]["c"] and side*(row["close"]-edge)>0
    bars = h if row.get("hour_chart") else q
    bar = next(u for u in bars if u["t"]+start == row["origin"])
    return box,dict(key=row["event"],x=row["symbol"].split("-")[0],type="context",model=row["model"],
                    dir="long" if side>0 else "short",origin=bar["l" if side>0 else "h"],msb=edge,
                    score=row["score"],confirmed=(row["msb"]-start)//60000)


def follow(row, start, cut, feed, fw):
    """Ask the same monitor to follow one frozen native origin up to this week's end."""
    box,e = context(row,start,feed)
    key = row["event"]
    watcher = fw.judge.NativeMonitor(box)
    stages, reviews = [], []
    volume = {}
    side = row["side"]
    for at in range(row["t"],cut+1,o.QUARTER):
        h4,h,q = clipped(feed,start,at)
        native = [e] if at == row["t"] else []
        if native:
            volume["impulse"] = h[-1]["rv"]
        # M3 alone does not read BTC. An empty reference prevents any hidden M4 dependency.
        alerts = watcher.step(h4,h,q,[],native)
        for a in alerts:
            assert a["key"] == key
            stage = dict(a,t=at,q_rv=q[-1]["rv"],h_rv=h[-1]["rv"],close=q[-1]["c"],
                         cloud1=fw.expands(h,side),cloud4=fw.expands(h4,side))
            if a["reason"] == "cloud or flipped neckline lost":
                stage.update(cause=trace.lost(side,q[-1],h[-1],e["msb"]))
            if a["stage"] == "retest":
                volume["retest"] = q[-1]["rv"]
            stages.append(stage)
        for a in fw.judge.tickets(native,[dict(v,x=e["x"]) for v in alerts]):
            if not a["follow"]:
                assert native
                continue
            assert at > row["t"] and a["stage"] == "review"
            a.update(evidence=fw.judge.evidence(a,watcher,SimpleNamespace(series=(h4,h,q))),
                     close=q[-1]["c"],levels=box,score=row["score"],symbol=row["symbol"],
                     cloud_volume=dict(volume),expanding=fw.expands(h,side) and fw.expands(h4,side),
                     observed=at)
            reviews.append(a)
        if key in watcher.closed:
            break
    assert len(reviews) == int(stages[-1]["stage"]=="review")
    return dict(event=key,arm=row["arm"],symbol=row["symbol"],t=row["t"],confirmed=row["msb"],
                side=side,model=row["model"],box=box,volume=volume,stages=stages),reviews


def read(b, symbols, fw, cut, check):
    feeds = {s:fw.Prefix(o.RUNTIME,s,b["start"],cut) for s in symbols}
    bars = {s:f.advance(cut) for s,f in feeds.items()}
    if check:
        raw = dict(book=bars,week=b["week"],expires=b["expires"]//1000,cut=cut//1000,start=b["start"]//1000)
        packet = json.dumps(raw,allow_nan=False,separators=(",",":")).encode()
        if b.get("monday"):
            packet = mon.strip_prices(packet)
        assert hashlib.sha256(packet).hexdigest() == b["feed_sha"]
    return feeds


def week(job):
    b, symbols, sources, check = job
    _,fw,paper = o.load_adapter()
    _,policy = k.adapter(fw,paper,symbols)
    start,cut = b["start"],b["cutoff"]
    data = read(b,symbols,fw,cut,True)
    watches, reviews = [], []
    for source in sources:
        item, followups = follow(source,start,cut,data[source["symbol"]],fw)
        watches.append(item)
        reviews.extend(followups)
    prefix = None
    if check and sources:
        at = (cut+max(start,min(t["t"] for t in sources)))//(2*o.QUARTER)*o.QUARTER
        early = [t for t in sources if t["t"] <= at]
        feeds = read(b,sorted({t["symbol"] for t in early}),fw,at,False)
        found = []
        for source,original in zip(sources,watches):
            if source["t"] > at:
                continue
            item, parts = follow(source,start,at,feeds[source["symbol"]],fw)
            stages = [r for r in original["stages"] if r["t"] <= at]
            volume = dict(original["volume"])
            if len(stages)==1:
                volume.pop("retest",None)
            assert item == dict(original,stages=stages,volume=volume)
            found.extend(parts)
        assert found == [t for t in reviews if t["observed"]<=at]
        prefix = dict(at=at,count=len(early))
    batch = dict(week=b["week"],expires_ms=b["expires"],reviews=reviews)
    decisions = o.decisions(batch,*x.WINDOWS[b["period"]],policy,fw)
    for result,a in zip(decisions,reviews):
        assert result["event"] == b["week"]+"/"+a["key"] and result["follow"]
        result.update(event=a["key"],arm=a["key"].split("/")[0],expanding=a["expanding"],
                      volume=a["cloud_volume"])
    assert len(decisions)==len(reviews)
    return dict(period=b["period"],week=b["week"],cutoff=cut,feed_sha=b["feed_sha"],
                prefix_check=prefix,watches=watches,rows=decisions)

def schedule(d):
    grouped = {}
    for b in d["batches"]:
        key = b["period"],b["week"]
        if key not in grouped or b["cutoff"]>grouped[key]["cutoff"]:
            grouped[key] = {k:v for k,v in b.items() if k not in ("rows","clocks")}
    eligible = defaultdict(list)
    for name in x.WINDOWS:
        for r in depth.index(d["batches"],name).values():
            if r["model"].startswith("M3"):
                assert (name,r["week"]) in grouped
                eligible[name,r["week"]].append(r)
    for j,(key,b) in enumerate(grouped.items()):
        symbols = tuple(s for s in d["symbols"] if s not in b["missing"])
        assert symbols == k.available(d["first"],b["start"])
        yield b,symbols,eligible[key],j%9==0 or b["week"]=="2026-11-30"


def overlap(batches):
    def index(name):
        return {v["event"]:v for b in batches if b["period"]==name for v in b["watches"]
                if x.u.START <= v["t"] < x.u.SPLIT}
    old,new = index("primary"),index("recent")
    assert old.keys()==new.keys()
    for key,v in old.items():
        other = new[key]
        stages = [s for s in other["stages"] if s["t"] < x.u.SPLIT]
        volume = dict(other["volume"])
        if len(stages)==1:
            volume.pop("retest",None)
        assert v == dict(other,stages=stages,volume=volume)
    return len(old)


def run(data, inputs):
    frozen = p.archive(p.REVIEWS,p.INPUTS["reviews"])
    for path,digest in frozen["sources"].items():
        if path!="swift":
            assert o.sha(o.SOURCE/path)==digest
    assert data["symbols"]==frozen["symbols"] and data["first"]==frozen["first"]
    assert {k:tuple(v) for k,v in data["windows"].items()}==x.WINDOWS
    with ProcessPoolExecutor(max_workers=3) as pool:
        batches = []
        for b in pool.map(week,schedule(data)):
            batches.append(b)
            if len(batches)%10==0:
                print(b["period"],b["week"],len(batches),flush=True)
    summary = {}
    for name in x.WINDOWS:
        group = [b for b in batches if b["period"]==name]
        watches = [v for b in group for v in b["watches"]]
        expected = {k for k,v in depth.index(data["batches"],name).items() if v["model"].startswith("M3")}
        assert len(watches) == len(expected) and {v["event"] for v in watches} == expected
        summary[name] = {}
        for arm in chart.ARMS:
            seq = [v for v in watches if v["arm"]==arm]
            stages = trace.summarize(seq)
            plans = [r for b in group for r in b["rows"] if r["arm"]==arm]
            assert len(plans)==stages["stages"].get("review",0)
            summary[name][arm] = dict(stages,plans=dict(Counter(r.get("skip","eligible") for r in plans)))
            print(name,arm,stages["stages"],summary[name][arm]["plans"],flush=True)
    return dict(sources=frozen["sources"],symbols=data["symbols"],first=data["first"],
                inputs=[*inputs,p.INPUTS["reviews"]],windows=x.WINDOWS,batches=batches,
                summary=summary,shared=overlap(batches))


def main(root):
    out = root/"okx26-chart-cloud.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = p.archive(BASE/"okx26-chart-monday.json.gz",cm.FEED)
    result = run(data,[cm.FEED])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

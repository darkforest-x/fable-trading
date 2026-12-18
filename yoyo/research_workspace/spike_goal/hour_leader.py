"""Route archived M4-B radar events to the pinned desk's existing leader follow-up.

.venv/bin/python -m yoyo.research_workspace.spike_goal.hour_leader <directory>
The cloud prompt is not a trade. Preserve the native chart origin, wait for
the actual pullback and rebound, and rank peers at that review's closed hour.
"""
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys
from types import SimpleNamespace

from . import capacity as k
from . import capital as c
from . import chart_cloud as cloud
from . import chart_quarter as chart
from . import depth
from . import observe as o
from . import peers as p
from . import reclaim as x


def rebase(series,shift):
    """Preserve all distances if a V4 anchor predates the NY week and its key would be signed."""
    if not shift:
        return series
    return tuple([dict(v,t=v["t"]+shift,end=v["end"]+shift) for v in part] for part in series)


def leaderboard(data,start,at):
    """Same last fully closed hourly price ratio over 24h as playbook_forward.scan."""
    moves = {}
    for symbol,feed in data.items():
        if symbol=="BTC-USDT-SWAP":
            continue
        _,h,_ = cloud.clipped(feed,start,at)
        assert h[-1]["end"]-h[-25]["end"]==p.DAY
        moves[symbol.split("-")[0]] = h[-1]["c"]/h[-25]["c"]
    return sorted(moves,key=moves.get,reverse=True)[:2]


def seed(row,start,feed,chart_hour):
    """Recover the native flush and chart cloud from closed candles at first visibility."""
    assert row["t"]==row["msb"] and row["side"]==1 and row["skip"]=="no_plan"
    assert row["model"]=="M4-B" and not row["recovery"]
    _,h,q = cloud.clipped(feed,start,row["t"])
    box = cloud.levels(row,start,feed,h)
    native = h if chart_hour else q
    origin = row["origin"]-start
    shift = max(0,-origin)
    anchor = next(a for a in native if a["t"]==origin)
    last = native[-1]
    assert last["c"]==row["close"] and last["end"]+start==row["t"]
    assert anchor["l"]<box["low"] and anchor["c"]<min(anchor[20],anchor[50])
    assert last["c"]>max(last[20],last[50])
    coin = row["symbol"].split("-")[0]
    key = f"{coin}-M4-B-{(origin+shift)//60000}"
    zone = sorted((last[20],last[50]))
    event = dict(key=key,x=coin,type="entry",model="M4-B",dir="long",origin=anchor["l"],
                 msb=zone[1],zone=zone,score=row["score"],ext=0,bar=(last["t"]+shift)//60000,
                 ref=last["c"],confirmed=(last["end"]+shift)//60000)
    reference = [b for b in h if origin-p.DAY<=b["t"]<=origin]
    assert len(reference)==(24 if origin%k.H else 25) and reference[-1]["end"]+start<=row["t"]
    return event,box,shift,max(b["h"] for b in reference)


def follow(row,start,cut,data,fw,chart_hour):
    feed = data[row["symbol"]]
    event,box,shift,target = seed(row,start,feed,chart_hour)
    watcher = fw.judge.NativeMonitor(box)
    path,reviews = [],[]
    volume = {}
    for at in range(row["t"],cut+1,o.QUARTER):
        h4,h,q = rebase(cloud.clipped(feed,start,at),shift)
        native = [event] if at==row["t"] else []
        if native:
            volume["impulse"] = h[-1]["rv"]
        # M4-B uses the parent radar's BTC observation, never the M4-A SMT comparison.
        obs = watcher.step(h4,h,q,[],native)
        for a in obs:
            assert a["key"]==event["key"] and a["target"]==target
            if a["stage"]=="retest":
                volume["retest"] = q[-1]["rv"]
            path.append(dict(a,t=at,close=q[-1]["c"],h_rv=h[-1]["rv"],q_rv=q[-1]["rv"]))
        for a in fw.judge.tickets(native,[dict(v,x=event["x"]) for v in obs]):
            if not a["follow"]:
                assert native
                continue
            assert at>row["t"] and path[-2]["stage"]=="retest"
            a.update(evidence=fw.judge.evidence(a,watcher,SimpleNamespace(series=(h4,h,q))),
                     close=q[-1]["c"],levels=box,score=row["score"],symbol=row["symbol"],
                     cloud_volume=dict(volume),leaders=leaderboard(data,start,at),observed=at)
            reviews.append(a)
        if event["key"] in watcher.closed:
            break
    assert len(reviews)==int(path[-1]["stage"]=="review")
    return dict(event=row["event"],arm=row["arm"],symbol=row["symbol"],t=row["t"],target=target,
                desk_key=event["key"],origin=row["origin"],shift=shift,volume=volume,stages=path),reviews


def week(job):
    b,symbols,rows,check,chart_hour = job
    _,fw,paper = o.load_adapter()
    _,policy = k.adapter(fw,paper,symbols)
    start,cut = b["start"],b["cutoff"]
    data = cloud.read(b,symbols,fw,cut,True)
    watches,raw = [],[]
    for row in rows:
        watch,alerts = follow(row,start,cut,data,fw,chart_hour)
        watches.append(watch)
        raw.extend((row,a) for a in alerts)
    prefix = None
    if check and rows:
        at = (cut+min(t["t"] for t in rows))//(2*o.QUARTER)*o.QUARTER
        early = cloud.read(b,symbols,fw,at,False)
        count,found = 0,[]
        for row,original in zip(rows,watches):
            if row["t"] > at:
                continue
            count += 1
            test,alerts = follow(row,start,at,early,fw,chart_hour)
            found.extend((row,a) for a in alerts)
            path = [s for s in original["stages"] if s["t"]<=at]
            volume = dict(original["volume"])
            if not any(t["stage"]=="retest" for t in path):
                volume.pop("retest",None)
            assert test == dict(original,stages=path,volume=volume)
        assert found==[(r,a) for r,a in raw if a["observed"]<=at]
        prefix = dict(at=at,count=count)
    batch = dict(week=b["week"],expires_ms=b["expires"],reviews=[a for _,a in raw])
    plans = o.decisions(batch,*x.WINDOWS[b["period"]],policy,fw)
    assert len(plans)==len(raw)
    for t,(row,a) in zip(plans,raw):
        assert t["follow"] and t["t"]>row["t"]
        t.update(desk=t["event"],event=row["event"],arm=row["arm"],leaders=a["leaders"],
                 volume=a["cloud_volume"],visible=row["t"])
    return dict(period=b["period"],week=b["week"],cutoff=cut,feed_sha=b["feed_sha"],
                prefix_check=prefix,watches=watches,rows=plans)

def schedule(data,chart_hour):
    groups,selected = {},defaultdict(list)
    for b in data["batches"]:
        key = b["period"],b["week"]
        if key not in groups or groups[key]["cutoff"]<b["cutoff"]:
            groups[key] = {k:v for k,v in b.items() if k not in ("rows","clocks")}
    for name in x.WINDOWS:
        for v in depth.index(data["batches"],name).values():
            if v["model"]=="M4-B":
                selected[name,v["week"]].append(v)
    for i,(key,b) in enumerate(groups.items()):
        symbols = tuple(s for s in data["symbols"] if s not in b["missing"])
        assert symbols==k.available(data["first"],b["start"])
        yield b,symbols,selected[key],i%10==0 or b["week"]=="2026-11-30",chart_hour


def verify_desk(name,group,desk):
    """Compare eligibility, levels and next quote at equal native first appearances."""
    records = [r for b in desk["batches"] if b["period"]==name for r in b["rows"] if r["model"]=="M4-B"]
    seen = {(r["event"],r["t"]) for r in records if not r["follow"]}
    matched = {b["week"]+"/"+v["desk_key"] for b in group for v in b["watches"]
               if v["arm"]=="V3" and (b["week"]+"/"+v["desk_key"],v["t"]) in seen}
    old = {r["event"]:r for r in records if r["follow"] and r["event"] in matched}
    new = {r["desk"]:r for b in group for r in b["rows"] if r["arm"]=="V3" and r["desk"] in matched}
    assert old.keys()==new.keys()
    for key,r in old.items():
        for field in ("t","score","close","skip","entry","entry_time","levels","plan"):
            assert json_value(r.get(field))==json_value(new[key].get(field)), (key,field)
    return dict(annotations=len(seen),same=len(matched),reviews=len(old),
                eligible=sum("levels" in r for r in old.values()))


def json_value(v):
    return list(v) if isinstance(v,tuple) else v

def run(data,inputs,chart_hour):
    desk = p.archive(p.REVIEWS,p.INPUTS["reviews"])
    assert data["symbols"]==desk["symbols"] and data["first"]==desk["first"]
    for path,digest in desk["sources"].items():
        if path!="swift":
            assert o.sha(o.SOURCE/path)==digest
    with ProcessPoolExecutor(max_workers=3) as pool:
        batches = list(pool.map(week,schedule(data,chart_hour)))
    summary,checked = {},{}
    for name in x.WINDOWS:
        group = [b for b in batches if b["period"]==name]
        watches = [v for b in group for v in b["watches"]]
        expected = {k for k,v in depth.index(data["batches"],name).items() if v["model"]=="M4-B"}
        assert len(watches)==len(expected) and {v["event"] for v in watches}==expected
        if chart_hour and name in o.PERIODS:
            checked[name] = verify_desk(name,group,desk)
            print(name,checked[name],flush=True)
        summary[name] = {}
        for arm in chart.ARMS:
            seq = [v for v in watches if v["arm"]==arm]
            stages = Counter(v["stage"] for w in seq for v in w["stages"])
            plans = [r for b in group for r in b["rows"] if r["arm"]==arm]
            assert len(plans)==stages["review"]
            summary[name][arm] = dict(observations=len(seq),stages=dict(stages),
                plans=dict(Counter(r.get("skip","eligible") for r in plans)))
            print(name,arm,summary[name][arm],flush=True)
    return dict(sources=desk["sources"],symbols=data["symbols"],first=data["first"],
                inputs=[*inputs,p.INPUTS["reviews"]],windows=x.WINDOWS,batches=batches,
                summary=summary,shared=cloud.overlap(batches),desk=checked)


def main(root):
    out = root/"okx26-hour-leader.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = p.archive(x.l.BASE/"okx26-quarter.json.gz",x.qc.FEED)
    recent = p.archive(x.wide.BASE/"okx26-recent.json.gz",x.uc.FEED)
    assert all(prior[k]==recent[k] for k in ("first","symbols"))
    data = dict(prior,batches=prior["batches"]+recent["batches"],windows=x.WINDOWS)
    result = run(data,[x.qc.FEED,x.uc.FEED],True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

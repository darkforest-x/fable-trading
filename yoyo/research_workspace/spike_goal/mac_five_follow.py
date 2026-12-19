"""Follow first visible Mac M5 structural M3 events on the existing desk clock.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_five_follow <directory>
Only the detector uses M5. The H1 range is frozen as of the original visibility
clock. The first and all later monitor calls use complete M15, H1 and H4 bars.
This stage does not simulate any fills.
"""
from collections import Counter, defaultdict
from pathlib import Path
import sys

from . import capital as c
from . import mac_five_pool as pool
from . import mac_half_follow as m
from . import observe as o
from . import peers as p

cloud = m.cloud
SOURCE = p.ROOT/"exp-spike-mac-five-pool-okx26-20261219-v1"/"okx26-mac-five-pool.json.gz"
SHA = "663aebc18cdd6401ad977c1bd2a3e4e12619de877ae7741d9764224cd7109ed7"


def align(batches):
    """Defer the context to the first desk clock, including same-close visibility."""
    cutoff = defaultdict(int)
    for b in batches:
        key = b["period"],b["week"]
        cutoff[key] = max(cutoff[key],b["cutoff"])
    packets,expired = [],defaultdict(list)
    for b in batches:
        end = cutoff[b["period"],b["week"]]
        rows = []
        for r in b["rows"]:
            if r.get("skip") in ("outside_period","repeat") or not r["model"].startswith("M3"):
                continue
            at = r["t"]
            assert r["skip"]=="no_plan" and at%o.FIVE==0 and r["arm"] in pool.five.ARMS
            assert r["origin"]+o.FIVE<=at and r["msb"]<=at
            review = (at+o.QUARTER-1)//o.QUARTER*o.QUARTER
            if review>end:
                assert end<at<=b["until"] and review>=r["expires"]
                expired[b["period"]].append(r["event"])
            else:
                rows.append(dict(r,t=review,visible=at))
        packets.append(dict(b,rows=rows))
    return packets,dict(expired)


def verify(rows,quarters,start):
    """Check M5 price bars against all of the desk prefix, without deriving a signal from it."""
    assert len(rows)==3*len(quarters)
    for j,q in enumerate(quarters):
        a,b,d = rows[3*j:3*j+3]
        assert a[0]==q["t"]+start==b[0]-o.FIVE==d[0]-2*o.FIVE
        assert (a[1],max(a[2],b[2],d[2]),min(a[3],b[3],d[3]),d[4])==(q["o"],q["h"],q["l"],q["c"])


def read(b,symbols,fw,cut,check):
    feeds = cloud.read(b,symbols,fw,cut,check)
    for sym,feed in feeds.items():
        begin = b["start"]-5*p.DAY
        with fw.connect(o.RUNTIME,sym) as db:
            raw = fw._read(db,sym,"5m",o.FIVE,begin,cut)
        verify(raw,feed.series[2],b["start"])
        feed.origin_five = raw
    return feeds


def context(row,start,feed):
    """Read the M5 origin and signal close and H1 pivots no later than first visibility."""
    at = row["visible"]
    assert at<=row["t"]<at+o.QUARTER and row["t"]%o.QUARTER==0
    _,h,_ = cloud.clipped(feed,start,at)
    raw = feed.origin_five
    def candle(t):
        assert t%o.FIVE==0 and raw[0][0]<=t<=at-o.FIVE
        stamp,_,hi,lo,close,_ = raw[(t-raw[0][0])//o.FIVE]
        assert stamp==t
        return dict(t=t-start,end=t+o.FIVE-start,l=lo,h=hi,c=close)
    bars = [candle(row["origin"]),candle(at-o.FIVE)]
    build = m.scoped(cloud.context,clipped=lambda *_:(None,h,bars))
    return build(dict(row,t=at),start,feed)


def week(job):
    follow = m.scoped(cloud.follow,context=context)
    packet = m.scoped(cloud.week,read=read,follow=follow,x=m.chain)(job)
    for row,w in zip(job[2],packet["watches"]):
        assert row["event"]==w["event"] and row["t"]==w["t"]
        w["visible"] = row["visible"]
    return packet


def main(root):
    out = root/"okx26-mac-five-follow.json.gz"
    if out.exists():
        raise FileExistsError(out)
    first = p.archive(SOURCE,SHA)
    last = p.archive(pool.LATE/"okx26-structure-five.json.gz",pool.FEED)
    assert all(first[k]==last[k] for k in ("native","first","minimum_stop","symbols"))
    assert first["native"]["engines"]==pool.radar.ENGINES and first["chart"]==o.sha(pool.mac.TAB)
    assert first["period"]=="m5" and first["inputs"]==pool.INPUTS
    assert {k:tuple(v) for doc in (first,last) for k,v in doc["windows"].items()}==m.chain.WINDOWS
    original = first["batches"]+last["batches"]
    batches,expired = align(original)
    data = dict(first,batches=batches,inputs=[SHA,pool.FEED])
    result = m.run(data,week)
    result.update(expired=expired)
    for name,summary in result["summary"].items():
        old = {k for k,r in cloud.depth.index(original,name).items() if r["model"].startswith("M3")}
        watches = [w for b in result["batches"] if b["period"]==name for w in b["watches"]]
        omit = set(expired.get(name,[]))
        assert old-omit=={w["event"] for w in watches} and len(old)==len(watches)+len(omit)
        summary.update(first_seen=len(old),expired=len(omit),
                       deferred=dict(Counter(str((w["t"]-w["visible"])//60000) for w in watches)))
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,m.__file__,pool.__file__,
        pool.five.__file__,pool.five.BRIDGE,pool.mac.TAB])})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

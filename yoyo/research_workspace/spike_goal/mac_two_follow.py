"""Rebuild H2 pivots on closed BTC-calendar hours for native M3 observations.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_two_follow <directory>
H2 chart candles use exact UTC opens. All subsequent monitor inputs keep their
original time frames, including native H1 and H4 cloud and M15 pullback volume.
"""
from pathlib import Path
import sys

from . import capital as c
from . import mac_half_follow as m
from . import mac_two_pool as pool
from . import mac_two_summer as summer
from . import observe as o
from . import peers as p

cloud = m.cloud
STEP = pool.ret.two.STEP
EARLY = "4a1ed0e73c32c2533a1e8595a34a5ddd4473f7729f1ba2b7af3d8fb4da7f2f68"


def candle(left,at,start,h,q):
    """Reconstruct only a requested, complete two-hour candle, even before M15 warmup."""
    assert left%STEP==at%STEP==0 and left+STEP<=at
    def bar(seq,unit):
        i = (left-start-seq[0]["t"])//unit
        count = STEP//unit
        assert i>=0 and i+count<=len(seq)
        rows = seq[i:i+count]
        for j,r in enumerate(rows):
            assert r["t"]+start==left+j*unit and r["end"]==r["t"]+unit
        return dict(t=left-start,end=left-start+STEP,l=min(r["l"] for r in rows),
                    h=max(r["h"] for r in rows),c=rows[-1]["c"])
    reference = bar(h,STEP//2)
    if left>=start+q[0]["t"]:
        assert reference==bar(q,o.QUARTER)
    return reference


def context(row,start,feed):
    at = row["t"]
    _,h,q = cloud.clipped(feed,start,at)
    times = {row["origin"]}
    if row["arm"]!="V3":
        times.update(int(float(x)*1000) for x in row["event"].split("/")[2:4])
    pivots = [candle(left,at,start,h,q) for left in sorted(times)]
    assert q[-1]["c"]==h[-1]["c"]==row["close"]
    # Only the event constructor sees H2 candles. The monitor retains true H1 inputs.
    build = m.scoped(cloud.context,clipped=lambda *_:(None,pivots,q))
    return build(dict(row,hour_chart=True),start,feed)


def week(job):
    follow = m.scoped(cloud.follow,context=context)
    return m.scoped(cloud.week,follow=follow,x=m.chain)(job)


def main(root):
    out = root/"okx26-mac-two-follow.json.gz"
    if out.exists():
        raise FileExistsError(out)
    first = p.archive(summer.SOURCE.with_name("okx26-mac-two-pool.json.gz"),EARLY)
    last = p.archive(pool.BASE/"okx26-mac-two-retest.json.gz",pool.SOURCE)
    assert all(first[k]==last[k] for k in ("symbols","first","native","period","minimum_stop"))
    assert first["period"]=="2H" and first["native"]["engines"]==pool.radar.ENGINES
    assert {k:tuple(v) for block in (first,last) for k,v in block["windows"].items()}==m.chain.WINDOWS
    data = dict(first,batches=first["batches"]+last["batches"],inputs=[EARLY,pool.SOURCE])
    result = m.run(data,week)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,pool.__file__,pool.ret.two.__file__])})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

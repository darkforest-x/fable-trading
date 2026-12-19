"""Follow only the weekly H4 M3 branch present in every standing Mac window.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_four_follow <directory>
Read the exact native H4 origin from the closed chart. The weekly neckline
remains the prior NY Monday edge; the subsequent monitor still sees M15/H1/H4.
"""
from pathlib import Path
import sys

from . import capital as c
from . import early_history as history
from . import early_week as early
from . import mac_half_follow as m
from . import observe as o
from . import peers as p

cloud = m.cloud
STEP = cloud.k.H*4


def context(row,start,feed):
    at = row["t"]
    assert row["arm"]=="V3" and at%STEP==row["origin"]%STEP==0
    assert row["origin"]+STEP<=at and start+p.DAY<at
    h4,h,q = cloud.clipped(feed,start,at)
    assert h4[-1]["c"]==h[-1]["c"]==q[-1]["c"]==row["close"]
    # cloud.context uses the hourly slot only to look up the origin on the V3 branch.
    build = m.scoped(cloud.context,clipped=lambda *_:(None,h4,q))
    return build(dict(row,hour_chart=True),start,feed)


def week(job):
    follow = m.scoped(cloud.follow,context=context)
    return m.scoped(cloud.week,follow=follow,x=m.chain)(job)


def main(root):
    out = root/"okx26-mac-four-follow.json.gz"
    if out.exists():
        raise FileExistsError(out)
    first = p.archive(early.EARLY/"okx26-early-history.json.gz",early.SOURCE)
    last = p.archive(p.ROOT/"exp-spike-four-retest-okx26-20261219-v1"/"okx26-four-retest.json.gz",history.fc.FEED)
    assert first["native"][1]==last["native"] and last["native"]["engines"]==history.radar.ENGINES
    assert all(first[k]==last[k] for k in ("symbols","first","minimum_stop"))
    assert {k:tuple(v) for packet in (first,last) for k,v in packet["windows"].items()}==m.chain.WINDOWS
    batches = [dict(b,rows=[r for r in b["rows"] if r["arm"]=="V3"]) for b in first["batches"]+last["batches"]]
    data = dict(last,batches=batches,period="4H",inputs=[early.SOURCE,history.fc.FEED])
    result = m.run(data,week)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,early.__file__,history.__file__])})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

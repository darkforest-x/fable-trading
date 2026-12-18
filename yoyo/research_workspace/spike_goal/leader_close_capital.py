"""Account for the exact-close M4-B additions to each original 15m chart.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.leader_close_capital <directory>
Require time-aligned source evidence and unchanged baseline orders before pricing.
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_cloud as cf
from . import chart_monday_capital as cm
from . import hour_leader_capital as hb
from . import observe as o
from . import peers as p

FEED = "55c8e99c602da5b5cc0a83196ba75207178108096021c5b646ed7be37d017707"


def verify(data,base):
    assert data["inputs"][0]==base["engine"]["inputs"][0]==cm.FEED
    for b in data["batches"]:
        watches = {r["event"]:r for r in b["watches"]}
        for t in b["rows"]:
            w = watches[t["event"]]
            assert t["model"]=="M4-B" and t["follow"] and w["t"]==t["visible"]<t["t"]
            assert t["visible"]%3_600_000==0
            if "levels" in t:
                assert t["entry_time"]==t["t"]+o.FIVE
                assert t["symbol"].split("-")[0] in t["leaders"]
                assert 0<t["volume"]["retest"]<1<t["volume"]["impulse"]
                assert t["levels"][1]==t["levels"][2]==w["target"]
    for name,book in base["periods"].items():
        assert all(t["model"]!="M4-B" for t in book["tickets"])


def main(root):
    out = root/"okx26-leader-close-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = p.archive(root/"okx26-leader-close.json.gz",FEED)
    old = p.archive(cf.BASE/"okx26-chart-monday-capital.json.gz",cf.CAPITAL)
    verify(data,old)
    result,caches = hb.run(root,data,FEED,old,[cf.CAPITAL])
    result["engine"]["sources"][Path(__file__).name]=o.sha(Path(__file__))
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__ == "__main__":
    main(Path(sys.argv[1]))

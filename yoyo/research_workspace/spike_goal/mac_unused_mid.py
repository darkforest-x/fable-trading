"""Do not pay for a second trip to an already visited M1 midpoint.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_unused_mid <directory>
The signal is priced one close later. A pre-signal midpoint touch is an
observation only, never an exit. Exclude the MSB candle itself.
"""
from collections import defaultdict
from pathlib import Path
import sys

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_payoff as m
from . import mac_quality as q
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-payoff-okx26-20261219-v1"/"okx26-mac-payoff.json.gz"
SHA = "657d09877cbac822e4791cdffe4deb4f09dd85c0d51bd68f47bd42adeb602f28"


def observed(r,times,high,low,close):
    """Use only high/low in (native MSB close, signal close] on the 5m closing grid."""
    start,end = r["msb"],r["t"]
    assert r["origin"]<start<=end and start%o.FIVE==end%o.FIVE==0
    i,j = map(int,times.searchsorted((start,end)))
    assert times[i]==start and times[j]==end and (j-i)*o.FIVE==end-start
    assert r["close"]==close[j] and r["side"] in (-1,1)
    hits = high[i+1:j+1]>=r["mid"] if r["side"]==1 else low[i+1:j+1]<=r["mid"]
    idx = np.flatnonzero(hits)
    return dict(msb=start,decision=end,mid=r["mid"],first=int(times[i+1+idx[0]]) if len(idx) else None)


def inputs(result):
    feeds = m.archives(result)
    archive = p.archive(SOURCE,SHA)
    assert all(archive[k]==result[k] for k in ("costs","risk","versions","inputs"))
    result["inputs"].append(SHA)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,m.__file__,q.__file__])})
    return feeds,archive["periods"]


def histories(name,rows):
    groups = defaultdict(dict)
    for key,row in rows.items():
        groups[row["symbol"]][key] = row
    for symbol,part in sorted(groups.items()):
        start = min(r["msb"] for r in part.values())
        end = max(r["t"] for r in part.values())
        assert end<=chain.WINDOWS[name][1]
        frame,digest = c.bars(symbol,start,end)
        arrays = (frame.index.as_unit("ms").asi8,frame.high.values,frame.low.values,frame.close.values)
        yield part,arrays,symbol,dict(start=start,end=end,digest=digest)


def sample(book,allowed):
    items = pc.subset(book,allowed)["tickets"]
    groups = dict(chain.cc.groups(items))
    return dict(n=len(groups["all"]),paired=chain.study.paired_sample(groups))


def main(root):
    out = root/"okx26-mac-unused-mid.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = q.load()
    feeds,archived = inputs(result)
    for name in chain.WINDOWS:
        book,prior,market,grid = opening(name)
        before,other = m.decisions(name,book,market,grid,feeds)
        assert before==archived[name]["gates"] and len(other)==archived[name]["other"]
        rows = m.reference(name,feeds,before.keys())
        facts,history = {},{}
        for part,arrays,symbol,meta in histories(name,rows):
            history[symbol] = meta
            for k,r in part.items():
                check = observed(r,*arrays)
                i = int(arrays[0].searchsorted(r["t"]))+1
                assert check==observed(r,*(x[:i] for x in arrays))
                facts[k] = check
        assert facts.keys()==before.keys()
        touched = {k for k,v in facts.items() if v["first"] is not None}
        keep = facts.keys()-touched
        record = q.audit(name,book,prior,market,grid,keep|other)
        result["periods"][name] = dict(record,facts=facts,history=history,
               visited=sample(book,touched),untouched=sample(book,keep))
        print(name,"mid already visited",len(touched),len(facts),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

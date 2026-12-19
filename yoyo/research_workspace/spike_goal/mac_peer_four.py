"""Isolate every native M4-A plan aligned with completed M3 votes on other coins.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_peer_four <directory>
The original M3 filter is fixed. Reallocate released slots, then measure the
influence of each NY source week with its two matched controls.
"""
from collections import Counter
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import cloud_m4 as prior
from . import mac_peer_majority as old
from . import mac_reclaim_calendar as cal
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-peer-majority-okx26-20261219-v1"/"okx26-mac-peer-majority.json.gz"
DIGEST = "4146e215b764c51ff5a8fb82aa763ad06568cb1292f98866160f8faedc86ca78"


def select(book,proof):
    """At the native signal only the original label and last closed peer vote can qualify."""
    all_ids,aligned,four = set(),set(),set()
    for t in book["tickets"]:
        if t["draw"]:
            continue
        k = t["event"]
        assert k not in all_ids
        all_ids.add(k)
        v = proof[k]
        assert v["signal"]==t["time"]-o.FIVE and v["side"]==t["side"]
        if v["clock"] is None:
            assert not v["keep"] and v["up"]==v["down"]==0
            continue
        assert v["clock"]<=v["signal"]<v["clock"]+o.QUARTER
        assert v["keep"]==(v["side"]*(v["up"]-v["down"])>0)
        if v["keep"]:
            aligned.add(k)
            if t["model"]=="M4-A":
                assert t["side"]==1
                four.add(k)
    assert all_ids==proof.keys()
    return aligned,four


def evaluate(name,inputs,before):
    book,_,market,grid = inputs
    aligned,ids = select(book,before["proof"])
    assert len(ids)==before["models"]["M4-A"]
    pool = prior.pc.subset(book,aligned)
    chain.check_book(pool,before["accounts"],market,grid)
    data = prior.pc.contrast(name,pool,before["accounts"],market,grid,ids)
    selected = prior.pc.subset(pool,ids)
    for label,account in data["accounts"].items():
        account["migration"] = prior.changed(before["accounts"][label],account)
    weeks = cal.blocks(selected["tickets"])
    influence = {date:cal.settle(selected,events,market,grid) for date,events in sorted(weeks.items())}
    summary = {label:cal.describe({date:row[label]["end"]-c.CAPITAL for date,row in influence.items()})
               for label in data["accounts"]}
    sources = dict(Counter(k.split("/")[0] for k in ids))
    return dict(data,chosen=sorted(ids),weeks=influence,profit=summary,counts=sources,
                independent=old.day.m.five.stats.cell(book["tickets"],ids))


def main(root):
    out = root/"okx26-mac-peer-four.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = old.day.m.restore(old.day.pool.LEDGER)
    baseline = p.archive(SOURCE,DIGEST)
    assert all(result[k]==baseline[k] for k in ("versions","costs","risk"))
    assert {k:tuple(v) for k,v in baseline["windows"].items()}==chain.WINDOWS
    assert baseline["sources"][old.RULE.name]==o.sha(old.RULE)
    assert baseline["sources"]["mac_peer_majority.py"]==o.sha(Path(old.__file__))
    result.update(windows=chain.WINDOWS)
    result["inputs"].append(DIGEST)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,old.__file__,old.RULE,prior.__file__,
        prior.pc.__file__,cal.__file__,old.day.m.__file__,old.day.m.five.stats.__file__,
        chain.__file__,chain.cc.__file__,chain.fv.__file__,chain.cap.__file__,c.__file__])})
    for name in chain.WINDOWS:
        result["periods"][name] = evaluate(name,start(name),baseline["periods"][name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

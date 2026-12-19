"""Match the one H4 V3 M3-B to the existing H1 order by economic terms.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_four_follow_capital <directory> <feed SHA>
Keep the H4 origin and score. Verify both random requests before reusing any
Nautilus fill. Value the effect only in the original standing account.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import mac_add_two as add
from . import mac_four_follow as signal
from . import mac_fund_observer as route
from . import mac_two_hour_capital as h2
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-hour-cloud-okx26-20261219-v1"/"okx26-hour-cloud-capital.json.gz"
SHA = "7e0852e144014b9dd7ce39d916134691948e16cc5b97fefc78ebb37dec793ad1"
PREFIX = "H4Cloud/"


def strict(old):
    """Require identical fresh terms including control entry times, stops and expiries."""
    copy = chain.cc.copier(old)

    def reuse(symbol,digest,parents,offset):
        actual,alt = copy(symbol,digest,parents,offset)
        indexed = {chain.cap.key(t):t for t in actual}
        assert len(indexed)==len(actual)==len(parents)==3
        for t in parents.values():
            archived = indexed[chain.cap.key(t)]
            assert archived["reused_from"]!=t["event"]
            assert chain.cc.contract(archived)==chain.cc.contract(t,offset)
            assert all(t[k]==archived[k] for k in ("matches","model","score"))
        return actual,alt
    return reuse


def main(root,digest):
    out = root/"okx26-mac-four-follow-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = p.archive(root/"okx26-mac-four-follow.json.gz",digest)
    assert data["inputs"]==[signal.early.SOURCE,signal.history.fc.FEED,p.INPUTS["reviews"]]
    (name,r), = [(b["period"],r) for b in data["batches"] for r in b["rows"] if "levels" in r]
    assert name=="preceding" and r["arm"]=="V3" and r["model"]=="M3-B" and r["follow"] and r["expanding"]
    assert r["side"]==-1 and r["volume"]["impulse"]>1>r["volume"]["retest"]>0
    original = p.archive(SOURCE,SHA)
    result,opening = chain.load(mid.EARLY)
    base,_,ref,_,market,grid = opening(name)
    assert all(original[k]==result[k] for k in ("risk","costs"))
    assert original["period"]==name and original["seed"]==20261219
    assert original["engine"]["versions"]==result["versions"]
    assert original["engine"]["sources"]["nautilus_independent.py"]==o.sha(h2.o.ROOT/"yoyo/layers/l3_backtest/nautilus_independent.py")
    _,_,_,_,_,rates = chain.rc.load()
    book,caches = chain.cap.period(name,data,rates,root,original["engine"],arms=(),windows=chain.WINDOWS,
                                  reuse=strict(original["extra"]),partial=True)
    assert not caches and book["reused"]==[r["event"]]
    h2.check(book,[r])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,add.__file__,
                                  route.__file__,h2.__file__,chain.cc.__file__,c.__file__])})
    result["inputs"].extend([digest,SHA])
    result.update(extra=book,seed=original["seed"])
    for key in chain.WINDOWS:
        if key!=name:
            result["periods"][key] = dict(added=[],unchanged_from=chain.early.LEDGER if key in chain.early.history.WINDOWS else chain.ref.DIGEST)
    rec = add.compare(name,base,ref,book,market,grid,lambda _:True,prefix=PREFIX)
    event = PREFIX+r["event"]
    assert rec["added"]==[event]
    rec["status"] = {label:route.disposition(a,event) for label,a in rec["accounts"].items()}
    result["periods"][name] = rec
    print(name,rec["status"],[round(t["net_r"],3) for t in book["tickets"]])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

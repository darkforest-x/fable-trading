"""Compare both H1 confirmation modes for upper recovery at equal exposure.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_upper_both_capital <directory> <feed SHA>
Use the same midpoint account for each mode. Classify shared receipts by
executed terms and distinguish different plans at the same quote.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_recovery_sides as ref
from . import mac_upper_both as both
from . import mac_upper_recovery_capital as single
from . import observe as o
from . import peers as p


def contrast(before,after):
    """Account for different execution terms even within the same symbol and quote."""
    def index(book):
        result = {}
        for t in book["tickets"]:
            if t["draw"]:
                continue
            assert t["side"]==-1 and t["model"]=="M1-D"
            k = (t["symbol"],t["time"])
            assert k not in result
            result[k] = t
        return result
    a,b = index(before),index(after)
    common = a.keys()&b.keys()
    same = {k for k in common if chain.cc.contract(a[k])==chain.cc.contract(b[k])}
    for k in same:
        assert a[k]["net_r"]==b[k]["net_r"] and b[k]["event"] in after["reused"]
    def stats(book,keys):
        tickets = [t for t in book["tickets"] if t["event"] in keys]
        return {label:ref.receipts(rows) for label,rows in chain.cc.groups(tickets)}
    result = dict(shared=sorted(same),changed=sorted(common-same),same_clock=len(common))
    for label,book,items in (("single",before,a),("both",after,b)):
        result[label] = {tag:stats(book,{items[k]["event"] for k in keys}) for tag,keys in
                         (("total",items.keys()),("same",same),("distinct",items.keys()-same))}
    return result


def main(root,digest):
    out = root/"okx26-mac-upper-both-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    previous = p.archive(ref.BASE/"okx26-mac-upper-recovery-capital.json.gz",ref.PAID)
    state = single.prepare(root,digest,feed_name="okx26-mac-upper-both.json.gz")
    result,_,feed = state[:3]
    assert feed["inputs"][0]==ref.FEED and feed["sources"][Path(both.__file__).name]==o.sha(Path(both.__file__))
    assert all(previous[k]==result[k] for k in ("versions","costs","risk"))
    assert {k:tuple(v) for k,v in previous["windows"].items()}==result["windows"]==chain.WINDOWS
    result["inputs"].extend([ref.PAID,ref.FEED])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,both.__file__,ref.__file__])})
    result,caches = single.settle(root,state,previous=previous["recovery"])
    for name,v in result["periods"].items():
        earlier = previous["periods"][name]
        for k,row in v["accounts"].items():
            assert row["prior_end"]==earlier["accounts"][k]["prior_end"]
            row["delta_vs_single"] = row["end"]-earlier["accounts"][k]["end"]
        comp = contrast(previous["recovery"][name],result["recovery"][name])
        assert comp["both"]["total"]["all"]["n"]==v["source_count"]
        v["contrast"] = comp
        print(name,len(comp["shared"]),len(comp["changed"]),comp["both"]["total"]["all"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

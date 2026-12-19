"""Compare paid targets and asymmetry of the single-side post-break recoveries.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_recovery_sides <directory>
Retain actual exit reasons, not chart extrema. Attributions use only settled
receipts. Neither side can use future outcomes for selection.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import mac_two_hour_capital as quote
from . import mac_union as union
from . import mac_upper_recovery_capital as upper
from . import observe as o
from . import peers as p

BASE = p.ROOT/"exp-spike-mac-upper-recovery-okx26-20261219-v1"
FEED = "ee053102c76493da3cc5dec5def0e2772ba757fbb6844b440b30323673bab59c"
PAID = "b54fc74e68a3f30e7e0ab2415a1ae1f09f8ca20799d3440f2f48a6a80fe1b96d"


def receipts(rows):
    """Both legs have equal initial risk. A paid exit requires native reason 4."""
    mid = far = wins = 0
    profits = losses = 0.
    for t in rows:
        paid = {int(leg["key"].rsplit("/",1)[1]):leg["reason"]==4 for leg in t["legs"]}
        assert len(t["legs"])==2 and set(paid)=={0,1} and (not paid[1] or paid[0])
        mid += paid[0]
        far += paid[1]
        value = sum(leg["net"] for leg in t["legs"])/2
        assert value==t["net_r"]
        wins += value>0
        profits += max(0,value)
        losses += min(0,value)
    return dict(n=len(rows),midpoint=mid,opposite=far,wins=wins,profits=profits,losses=losses,net=profits+losses)


def sample(name,batches,side):
    result = []
    for b in batches:
        if b["period"]!=name:
            continue
        for r in b["rows"]:
            if r["arm"]!="V4.2" or not r["recovery"] or "levels" not in r:
                continue
            assert r["model"]==("M1-C" if side==1 else "M1-D") and r["side"]==side
            assert r["entry_time"]==r["t"]+o.FIVE and r["origin"]<r["msb"]<=r["plan_time"]<r["t"]
            assert r["levels"]==[r["stop"],r["mid"],r["target"]]
            result.append(r)
    return result


def evaluate(rows,source,market,grid):
    book = mac.pc.subset(source,{r["event"] for r in rows})
    quote.check(book,rows)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    groups = dict(chain.cc.groups(book["tickets"]))
    result = {}
    for label,items in groups.items():
        account = chain.fv.value(items,alt,market,grid)
        funded = {t["event"] for t in account["accepted"]}
        actual = [t for t in items if t["event"] in funded]
        total,taken = receipts(items),receipts(actual)
        assert taken["n"]==account["trades"] and taken["wins"]==account["win"]
        result[label] = dict(account=account,independent=total,funded=taken)
    return dict(groups=result,events=[r["event"] for r in rows],paired=chain.study.paired_sample(groups))


def main(root):
    out = root/"okx26-mac-recovery-sides.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,_ = mac.load(union.ROOT,union.SHA)
    raw = p.archive(BASE/"okx26-mac-upper-recovery.json.gz",FEED)
    upper_paid = p.archive(BASE/"okx26-mac-upper-recovery-capital.json.gz",PAID)
    assert FEED in upper_paid["inputs"] and all(result[k]==upper_paid[k] for k in ("risk","costs","versions"))
    lower = [b for doc,_ in upper.signal.low.inputs() for b in doc["batches"]]
    def schedule(batches):
        return sorted((b["period"],b["week"],b["feed_sha"],b["cutoff"],b["decisions"]) for b in batches)
    assert schedule(lower)==schedule(raw["batches"])
    result.update(windows=chain.WINDOWS,packets=len(lower))
    result["inputs"].extend([FEED,PAID,*raw["inputs"]])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,mac.__file__,mac.pc.__file__,
        union.__file__,upper.__file__,upper.signal.low.__file__,chain.__file__,chain.cc.__file__,quote.__file__,
        chain.fv.__file__,chain.study.__file__,c.__file__])})
    for name in chain.WINDOWS:
        a = opening(name)
        market,grid,source = a[4],a[5],a[7]
        record = {}
        for label,side,rows,book in (("lower",1,lower,source),("upper",-1,raw["batches"],upper_paid["recovery"][name])):
            group = sample(name,rows,side)
            evidence = evaluate(group,book,market,grid)
            if side==-1:
                assert {k:v["account"] for k,v in evidence["groups"].items()}==upper_paid["periods"][name]["standalone"]
            record[label] = evidence
            print(name,label,evidence["groups"]["all"]["independent"],flush=True)
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

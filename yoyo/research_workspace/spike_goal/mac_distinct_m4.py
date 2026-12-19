"""Add M4-A with distinct native BTC anchors to the M15 reclaim account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_distinct_m4 <directory>
Keep original event IDs for tie priority. Joining is by observed BTC evidence,
never by settlement, receipt duration or the random clocks' unrelated prices.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import mac_fund_observer as route
from . import mac_reclaim_weeks as reclaim
from . import mac_smt_anchor as anchor
from . import mac_union as union
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-smt-anchor-okx26-20261219-v1"/"okx26-mac-smt-anchor.json.gz"
SHA = "eb1f7c23bfe2f9e30e0f39db5ba9d87caa8b6726a9ddaa00360ea3e3aa7fd70f"


def distinct(v):
    """The two native sets of BTC hour opens must be nonempty and disjoint."""
    a,b = set(v["first"]),set(v["second"])
    assert v["shared"]==(v["smt"] and not a.isdisjoint(b))
    if not v["smt"]:
        return False
    assert a and b and v["signal"]>=max(a|b)+3600
    return a.isdisjoint(b)


def load():
    result,opening = anchor.pace.load()
    small,other,_ = mac.load(union.ROOT,union.SHA)
    audit = p.archive(SOURCE,SHA)
    prior = p.archive(reclaim.ROOT/"okx26-mac-cross-reclaim.json.gz",reclaim.LEDGER)
    assert all(result[k]==small[k]==audit[k]==prior[k] for k in ("versions","risk","costs"))
    assert prior["windows"]==audit["windows"] and anchor.pace.SOURCE in audit["inputs"]
    assert union.LEDGER in prior["inputs"] and reclaim.base.LEDGER in prior["inputs"]
    assert audit["sources"][anchor.RULE.name]==o.sha(anchor.RULE)
    result["inputs"].extend([SHA,reclaim.LEDGER,union.SHA])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,anchor.__file__,anchor.RULE,
       mac.__file__,route.__file__,union.__file__,chain.__file__,chain.rc.__file__,chain.fv.__file__,c.__file__])})

    def start(name):
        big,_,market,grid = opening(name)
        a,_,_,_,_,clocks,chart = other(name)[:7]
        assert (clocks==grid).all()
        ref = prior["periods"][name]
        base,copies = chain.extend(a,chart,ref["parents"])
        assert copies==ref["copies"]
        chain.check_book(base,ref["accounts"],market,grid)
        doc = audit["periods"][name]
        proofs = doc["proofs"]
        actual = {t["event"]:t for t in big["tickets"] if not t["draw"]}
        assert proofs.keys()=={k for k,t in actual.items() if t["model"]=="M4-A"}
        assert all(v["signal"]*1000==actual[k]["time"]-o.FIVE and v["score"]==actual[k]["score"]
                   for k,v in proofs.items())
        selected = {k for k,v in proofs.items() if distinct(v)}
        rejected = {k for k,v in proofs.items() if v["shared"]}
        before = route.pc.subset(big,actual.keys()-rejected)
        chain.check_book(before,doc["accounts"],market,grid)
        assert doc["cells"]["distinct"]==anchor.cell(big["tickets"],selected)
        return base,ref["accounts"],big,selected,market,grid
    return result,start


def evaluate(name,inputs):
    base,prior,big,selected,market,grid = inputs
    book,copies,source = route.routed(base,big,selected)
    union.prior.verify_aliases(base,source,{},copies)
    added = selected-copies.keys()
    record = chain.measure(name,book,market,grid)
    actual = {t["event"]:t for t in source["tickets"] if not t["draw"]}
    for label,v in record["accounts"].items():
        ref = prior[label]
        impact = chain.effect(ref,v,added)
        v.update(impact=impact,prior_end=ref["end"],prior_dd=ref["max_dd"])
        taken = [r for r in v["accepted"] if r["event"] in added]
        assert len(taken)==impact["added"] and abs(sum(t["net"] for t in taken)-impact["net"])<1.e-6
        v["m4_wins"] = sum(r["net"]>0 for r in taken)
        assert all(actual[t["event"]]["model"]=="M4-A" for t in taken)
    assert record["accounts"]["all"]["candidates"]==prior["all"]["candidates"]+len(added)
    record.update(added=sorted(added),copies=copies,signals=anchor.cell(big["tickets"],added))
    a = record["accounts"]["all"]
    print(name,len(added),len(copies),a["impact"]["added"],round(a["impact"]["net"],2),
          round(a["impact"]["delta"],2),round(a["max_dd"]*100,2),round(a["bound"]["peak"],2),
          [round(v["end"],2) for v in record["accounts"].values()],flush=True)
    return record


def main(root):
    out = root/"okx26-mac-distinct-m4.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = load()
    for name in chain.WINDOWS:
        result["periods"][name] = evaluate(name,start(name))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

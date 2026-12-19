"""Require discount to the native origin VWAP instead of directional extension.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_origin_pullback <directory>
Use only the already visible single-symbol confirmation fields. Reconcile
delayed prices and ledger values separately after grouping.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_origin_vwap as source
from . import observe as o
from . import peers as p

FILE = p.ROOT/"exp-spike-mac-origin-vwap-okx26-20261219-v1"/"okx26-mac-origin-vwap.json.gz"
SHA = "11e6a9bf68ff63aafe0fe2ec78103b31e395f4d0bf6dfca920b1a7df763ca26c"


def rule(v):
    """Use the decision close and original anchored mean only. Ties never qualify."""
    assert v["side"] in (-1,1)
    average = v["average"]
    return average is not None and v["side"]*(v["close"]-average)<0


def describe(items,account):
    """Paid values and potential payout at funded terms. Never consumed by the rule."""
    accepted = {r["event"]:r for r in account["accepted"]}
    rows = [t for t in items if t["event"] in accepted]
    assert len(rows)==len(accepted)==account["trades"]
    positive = sum(t["net"] for t in accepted.values() if t["net"]>0)
    negative = sum(t["net"] for t in accepted.values() if t["net"]<0)
    assert abs(positive+negative-account["components"]["net"])<1.e-6
    def room(t):
        avg = sum(t["targets"])/2
        quote = t["price"]
        return (t["side"]*(avg-quote)-quote*(c.TAKER+c.SLIP)-avg*c.MAKER)/t["risk"]
    return dict(profits=positive,losses=negative,full_plan_r=sum(map(room,rows)),n=len(rows),
                paid_r=sum(t["net_r"] for t in rows))


def load():
    day = source.day
    result,opening,_ = day.m.restore(day.pool.LEDGER)
    old = p.archive(FILE,SHA)
    assert old["sources"][source.RULE.name]==o.sha(source.RULE)
    assert old["sources"][Path(source.__file__).name]==o.sha(Path(source.__file__))
    assert all(result[k]==old[k] for k in ("risk","costs","versions"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    result.update(windows=chain.WINDOWS)
    result["inputs"].append(SHA)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,source.__file__,source.RULE,day.__file__,
             day.peer.__file__,day.peer.q.__file__,day.stopped.__file__,day.stopped.blocks.__file__,day.m.__file__,
             day.m.five.stats.__file__,chain.__file__,chain.cc.__file__,chain.fv.__file__,c.__file__])})
    return result,opening,old


def evaluate(name,inputs,before):
    day = source.day
    book,ref,market,grid = inputs
    original = before["proof"]
    held = {k for k,v in original.items() if v["keep"]}
    chain.check_book(day.peer.q.pc.subset(book,held),before["accounts"],market,grid)
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    assert actual.keys()==original.keys()
    proof = {}
    for k,t in actual.items():
        v = original[k]
        assert v["signal"]==grid[t["i"]-1]==t["time"]-o.FIVE and v["side"]==t["side"]
        assert v["close"]==market[t["symbol"]][0][t["i"]-1]
        assert v["average"] is not None and v["keep"]==(v["side"]*(v["close"]-v["average"])>0)
        proof[k] = dict(signal=v["signal"],keep=rule(v))
    eligible = {k for k,v in proof.items() if v["keep"]}
    assert held.isdisjoint(eligible)
    data = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,data)
    stats = {}
    for label,items in chain.cc.groups(book["tickets"]):
        stats[label] = {k:describe(items,a[label]) for k,a in
                        (("full",ref),("extension",before["accounts"]),("pullback",data["accounts"]))}
    return dict(data,stats=stats,neutral=len(actual)-len(held)-len(eligible))


def main(root):
    out = root/"okx26-mac-origin-pullback.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,old = load()
    for name in chain.WINDOWS:
        result["periods"][name] = evaluate(name,start(name),old["periods"][name])
    result["shared"] = source.day.peer.overlap(result["periods"])
    assert result["shared"]==old["shared"]
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

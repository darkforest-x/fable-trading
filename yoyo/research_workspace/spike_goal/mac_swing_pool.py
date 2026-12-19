"""Apply the existing 24h ordered swing rule to every executable Mac event.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_swing_pool <directory>
Only native confirmation fields and 289 closed M5 prices reach the Swift rule.
Report both filled and independent final-leg outcomes after membership is fixed.
"""
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_binding_limit as fields
from . import mac_day_room as day
from . import mac_middle_swing as prior
from . import mac_visible_swing as old
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-binding-limit-okx26-20261219-v1"/"okx26-mac-binding-limit.json.gz"
DIGEST = "34d96f4cc3549ee18adc11af972c687e030568daeae8e217d14d79007fab31c0"


def probe(r,t,market,grid):
    at = r["signal"]
    assert r["model"]==t["model"] and r["origin"]<at
    return old.probe(dict(symbol=r["symbol"],side=r["side"],close=r["close"],t=at,target=r["target"]),t,market,grid)


def totals(items,keys):
    """Require final limit receipts, not simple close or wick touches."""
    n = first = final = 0
    for t in items:
        if t["event"] not in keys:
            continue
        legs = {v["key"].rsplit("/",1)[1]:v["reason"]==4 for v in t["legs"]}
        assert legs.keys()=={"0","1"} and not (legs["1"] and not legs["0"])
        first += legs["0"]
        final += legs["1"]
        n += 1
    return dict(n=n,first=first,final=final)


def evaluate(name,inputs,raw,subset,exe):
    book,ref,market,grid = inputs
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    assert actual.keys()==raw.keys() and subset.keys()<=actual.keys()
    ids = list(actual)
    proof = {}
    for offset in range(0,len(ids),512):
        keys = ids[offset:offset+512]
        queries = [probe(raw[k],actual[k],market,grid) for k in keys]
        for k,q in zip(keys,queries):
            proof[k] = dict(old.witness(q),signal=raw[k]["signal"])
            if k in subset:
                assert proof[k]==subset[k]
        assert day.pace.native.invoke(exe,queries)==[proof[k]["keep"] for k in keys]
    data = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,data)
    keep = {k for k,v in proof.items() if v["keep"]}
    paid = {}
    for label,items in chain.cc.groups(book["tickets"]):
        acc = data["accounts"][label]
        funded = {v["event"] for v in acc["accepted"]}
        assert funded<=keep
        stats = dict(passed=totals(items,keep),other=totals(items,proof.keys()-keep),funded=totals(items,funded))
        assert stats["passed"]["n"]+stats["other"]["n"]==len(items)
        assert stats["funded"]["n"]==acc["trades"]
        paid[label] = stats
    return dict(data,checked=len(subset),paid=paid)


def main(root):
    out = root/"okx26-mac-swing-pool.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    meta = p.archive(SOURCE,DIGEST)
    earlier = p.archive(prior.FILE,prior.SHA)
    for src,module in ((meta,fields),(earlier,old)):
        assert all(result[k]==src[k] for k in ("versions","risk","costs"))
        assert {k:tuple(v) for k,v in src["windows"].items()}==chain.WINDOWS
        path = Path(module.__file__)
        assert src["sources"][path.name]==o.sha(path)
    assert earlier["sources"][old.RULE.name]==o.sha(old.RULE)
    result["inputs"].extend([DIGEST,prior.SHA])
    result.update(windows=chain.WINDOWS)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,old.__file__,old.RULE,prior.__file__,
        fields.__file__,day.__file__,day.peer.__file__,day.peer.q.__file__,day.stopped.__file__,day.m.__file__,
        day.m.five.stats.__file__,chain.__file__,chain.cc.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = old.build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),meta["periods"][name]["proof"],
                                               earlier["periods"][name]["proof"],exe)
    result["shared"] = day.peer.overlap(result["periods"])
    assert result["shared"]==meta["shared"]
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

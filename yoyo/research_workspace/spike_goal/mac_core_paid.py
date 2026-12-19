"""Isolate waiting for partial payment on the established midpoint contracts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_core_paid <directory>
Compare original representatives, full-tape representatives, waiting on the
same population, then the registered broader paid-second account in that order.
"""
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_midpoint_first as previous
from . import observe as o
from . import peers as p

paid = previous.paid
INPUT = p.ROOT/"exp-spike-mac-midpoint-first-okx26-20261219-v1"/"okx26-mac-midpoint-first.json.gz"
SHA = "02e63c0616fe235ff2d02291900336deec1ed15aa91a4a5fa6ec559068082ec8"


def bridge(original,raw,waiting,expanded,anchors):
    """Compare adjacent account endpoints; never sum isolated ticket outcomes."""
    add = set(expanded["status"])-anchors
    outside = chain.effect(waiting,expanded,add)
    assert outside["added"]==expanded["outside"]["n"]
    assert abs(outside["net"]-expanded["outside"]["net"])<1.e-6
    terms = raw["end"]-original["end"]
    wait = waiting["end"]-raw["end"]
    delta = expanded["end"]-original["end"]
    assert abs(terms+wait+outside["delta"]-delta)<1.e-6
    return dict(representation=terms,wait=wait,outside=outside,total=delta)


def check_mixed(items,market,grid,anchors,exe,ref):
    labels,chosen = previous.select(items,anchors,exe)
    assert labels==ref["status"]
    assert all(v==ref[k] for k,v in c.allocate(chosen,market,grid).items())


def evaluate(name,inputs,ref,exe,other):
    base,original,book,market,grid = inputs
    info = previous.links(base,book)
    assert not info["absent"] and all(ref[k]==v for k,v in info.items())
    anchors = set(info["mapping"].values())
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    accounts,comparison,raw = {},{},{}
    for label,items in chain.cc.groups(book["tickets"]):
        expanded = ref["accounts"][label]
        check_mixed(items,market,grid,anchors,other,expanded)
        core = [t for t in items if t["event"] in anchors]
        simple = chain.fv.value(core,alt,market,grid)
        raw[label] = simple
        value = paid.evaluate(core,simple,alt,market,grid,exe)
        comparison[label] = bridge(original[label],simple,value,expanded,anchors)
        accounts[label] = value
    assert abs(comparison["all"]["total"]-ref["vs_midpoint"]["delta"])<1.e-6
    if name=="recent":
        k = ref["eth"]["key"]
        info["eth"] = dict(key=k,raw=previous.mid.half.add.obs.disposition(raw["all"],k),
            waiting=accounts["all"]["status"][k],expanded=ref["eth"]["new"],
            net=next((r["net"] for r in accounts["all"]["accepted"] if r["event"]==k),None))
    diff = comparison["all"]
    print(name,round(diff["representation"],2),round(diff["wait"],2),round(diff["outside"]["delta"],2),
          [round(v["end"],2) for v in accounts.values()],flush=True)
    return dict(info,accounts=accounts,comparison=comparison,raw=raw)


def main(root):
    out = root/"okx26-mac-core-paid.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = previous.mid.load()
    baseline = p.archive(INPUT,SHA)
    assert all(result[k]==baseline[k] for k in ("risk","costs","versions"))
    assert baseline["inputs"]==result["inputs"]+[previous.SHA]
    assert baseline["sources"]["mac_midpoint_first.py"]==o.sha(Path(previous.__file__))
    result["inputs"].append(SHA)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,previous.__file__,previous.RULE,
        previous.mid.__file__,paid.__file__,paid.RULE,paid.limit.__file__,chain.fv.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = paid.build(Path(folder))
        other = previous.build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),baseline["periods"][name],exe,other)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

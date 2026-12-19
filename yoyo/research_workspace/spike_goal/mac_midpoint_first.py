"""Limit openings when flat to the original midpoint portfolio's contracts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_midpoint_first <directory>
Keep full-pool economic representatives, priority and both control clocks.
Use only same-quote membership, never eventual funding, as the source flag.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_middle_swing as mid
from . import mac_paid_second as paid
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacMidpointFirst.swift"
BEFORE = p.ROOT/"exp-spike-mac-paid-second-okx26-20261219-v1"/"okx26-mac-paid-second.json.gz"
SHA = "b4ddbd9cedaabf387a830544ddb7bcea895bf65803b9b5b18688b77ee4c2b931"


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let request = try JSONDecoder().decode(MacMidpointFirst.self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(request.route()))
""")
    exe = tmp/"anchor"
    subprocess.run(["swiftc","-O",str(RULE),str(paid.RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def links(base,book):
    """Economic equality uses the time, symbol, side, entry, stop, limits and expiry."""
    broad = {chain.cc.contract(t):t["event"] for t in book["tickets"] if not t["draw"]}
    assert len(broad)==sum(not t["draw"] for t in book["tickets"])
    mapping,missing = {},[]
    for t in base["tickets"]:
        if not t["draw"]:
            k = chain.cc.contract(t)
            if k in broad:
                mapping[t["event"]] = broad[k]
            else:
                missing.append(t["event"])
    assert len(mapping)==len(set(mapping.values())) and mapping
    delta = mid.half.audit(book,base,{},mapping)
    return dict(mapping=mapping,absent=sorted(missing),roundoff=delta)


def invoke(exe,rows,anchors):
    offers = [r["event"] for r in rows if r["kind"]==1]
    payload = dict(rows=rows,anchors=sorted(anchors.intersection(offers)))
    labels = json.loads(subprocess.check_output([exe],input=json.dumps(payload).encode()))
    assert len(labels)==len(offers)==len(set(offers))
    return dict(zip(offers,labels))


def select(items,anchors,exe,cut=None):
    rows = paid.messages(items)
    labels = invoke(exe,rows,anchors)
    if cut is not None:
        prefix = invoke(exe,[r for r in rows if r["at"]<=cut],anchors)
        assert prefix=={t["event"]:labels[t["event"]] for t in items if t["i"]<=cut}
    # Independently reconstruct the exact occasions on which the account was flat.
    live,offered,accepted = [],[],[]
    for t in sorted(items,key=paid.limit.order):
        k = t["event"]
        live = [z for z in live if z>t["i"]]
        assert (labels[k]=="outside")==bool(not live and k not in anchors)
        if labels[k]!="outside":
            offered.append(t)
        if labels[k] in paid.PAID:
            live.append(t["last"])
            accepted.append(t)
    assert paid.observe(offered)=={k:v for k,v in labels.items() if v!="outside"}
    return labels,accepted


def account(items,alt,market,grid,anchors,exe,prior):
    assert paid.observe(items)==prior["status"]
    was = [t for t in items if prior["status"][t["event"]] in paid.PAID]
    check = c.allocate(was,market,grid)
    assert all(check[k]==prior[k] for k in check)
    labels,selected = select(items,anchors,exe,len(grid)//2)
    out = chain.fv.value(selected,alt,market,grid)
    assert not out["skips"] and len(selected)==out["trades"]
    stress = chain.cap.downside(items,alt)
    if any(x is not y for x,y in zip(stress,items)):
        other,adverse = select(stress,anchors,exe)
        value = c.allocate(adverse,market,grid)
        assert not value["skips"]
        out.update(original_stress=out["stress"],stress_changed=sum(v!=labels[k] for k,v in other.items()),
                   stress={k:value[k] for k in ("end","max_dd","trades")})
    extra = [r for r in out["accepted"] if r["event"] not in anchors]
    assert all(labels[r["event"]]=="second" for r in extra)
    return dict(out,status=labels,counts=dict(Counter(labels.values())),candidates=len(items),
        attribution=paid.breakdown(items,out,labels),prior_end=prior["end"],prior_dd=prior["max_dd"],
        impact=chain.effect(prior,out,set()),outside=dict(n=len(extra),wins=sum(r["net"]>0 for r in extra),
                                                          net=sum(r["net"] for r in extra)))


def evaluate(name,inputs,ref,exe):
    base,original,book,market,grid = inputs
    meta = links(base,book)
    anchor = set(meta["mapping"].values())
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    groups = dict(chain.cc.groups(book["tickets"]))
    matched = {t["event"] for t in groups["matched"]}
    assert all({t["event"] for t in groups[k]}==matched for k in ("random1","random2"))
    accounts = {k:account(items,alt,market,grid,anchor,exe,ref[k]) for k,items in groups.items()}
    actual = accounts["all"]
    baseline = original["all"]
    changed = [dict(t,event=meta["mapping"].get(t["event"],"Absent/"+t["event"])) for t in baseline["accepted"]]
    effect = chain.effect(dict(baseline,accepted=changed),actual,set(actual["status"])-anchor)
    assert effect["added"]==actual["outside"]["n"] and effect["net"]==actual["outside"]["net"]
    if name=="recent":
        k = meta["mapping"][mid.mixed.ETH]
        meta["eth"] = dict(key=k,old=ref["all"]["status"][k],new=actual["status"][k],
                           net=next((v["net"] for v in actual["accepted"] if v["event"]==k),None))
    print(name,len(anchor),len(meta["absent"]),actual["counts"],actual["outside"],
          [round(a["end"],2) for a in accounts.values()],round(100*actual["max_dd"],2),flush=True)
    return dict(meta,accounts=accounts,vs_midpoint=effect,midpoint_end=baseline["end"])


def main(root):
    out = root/"okx26-mac-midpoint-first.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = mid.load()
    prior = p.archive(BEFORE,SHA)
    assert all(prior[k]==result[k] for k in ("risk","costs","versions"))
    assert prior["sources"]["mac_paid_second.py"]==o.sha(Path(paid.__file__))
    assert prior["inputs"]==result["inputs"][:-2]
    result["inputs"].append(SHA)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,paid.RULE,paid.__file__,
        mid.__file__,paid.limit.__file__,chain.__file__,chain.cap.__file__,chain.cc.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),prior["periods"][name]["accounts"],exe)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

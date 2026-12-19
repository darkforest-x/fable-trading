"""Protect one of two positions for the quoted Mac midpoint plus M4-A universe.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_reserve_core <directory>
No displacement at a later signal. Use unchanged quote priority and retirements.
Compute the hindsight envelope only after the causal allocations are frozen.
"""
from collections import Counter
from math import exp
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_midpoint_first as match
from . import mac_native_traps_capital as prior
from . import mac_weekly_breadth as history
from . import mac_winner_budget as upper
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacReserveCore.swift"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let stream = try JSONDecoder().decode([MacReserveCore.Message].self, from: data)
var book = MacReserveCore()
let responses = stream.compactMap { book.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(responses))
""")
    path = folder/"reserve"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(path)],check=True)
    return path


def route(items,core,exe,cut):
    """Send membership at quote, release only on actual final settlement."""
    assert c.SLOTS==2
    live,labels,stream,paid = [],{},{},[]
    for t in sorted(items,key=match.paid.limit.order):
        k,s,i = t["event"],t["symbol"],t["i"]
        assert i<t["last"] and k not in labels
        q = dict(event=k,symbol=s,core=k in core)
        stream.setdefault((i,1),[]).append(dict(q,at=i,kind=1))
        stream.setdefault((t["last"],0),[]).append(dict(q,at=t["last"],kind=0))
        live = [a for a in live if a["last"]>i]
        if any(a["symbol"]==s for a in live):
            labels[k] = "busy"
        elif len(live)==c.SLOTS:
            labels[k] = "capacity"
        elif k not in core and any(a["event"] not in core for a in live):
            labels[k] = "reserved"
        else:
            labels[k] = "core" if k in core else "outside"
            live.append(t)
            paid.append(t)
    rows = [r for z in sorted(stream) for r in stream[z]]
    run = match.paid.check
    assert run(exe,rows)==labels
    if cut is not None:
        prefix = [r for r in rows if r["at"]<=cut]
        assert run(exe,prefix)=={t["event"]:labels[t["event"]] for t in items if t["i"]<=cut}
    return labels,paid


def ceiling(items,core,market,grid,original):
    """Relax losses and drawdown but retain both symbol and non-core concurrency."""
    from . import mac_reserve_bound as bound
    paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in items}
    assert chain.mk.compute(items,paths)==original["original"]["bound"]
    rows,bonus,factor = upper.credits(items,paths)
    assert len(rows)==original["winners"] and exp(bonus)==original["peak_factor"]
    assert factor==original["admission_factor"]
    best = bound.maximum(rows,core)
    assert best<=original["counts"]["all"]["log_upper"][-1]+1e-8
    end = c.CAPITAL*exp(best+upper.ROUND_UP)
    return dict(end=end,peak=end*exp(bonus),hindsight_only=True)


def account(items,core,alt,market,grid,old,exe):
    labels,paid = route(items,core,exe,len(grid)//2)
    result = chain.fv.value(paid,alt,market,grid)
    assert not result["skips"] and result["trades"]==len(paid)
    stress = chain.cap.downside(items,alt)
    if any(a is not b for a,b in zip(stress,items)):
        changed,stress_paid = route(stress,core,exe,None)
        value = c.allocate(stress_paid,market,grid)
        assert not value["skips"]
        result.update(stress_changed=sum(v!=changed[k] for k,v in labels.items()),
                      stress={k:value[k] for k in ("end","max_dd","trades")})
    prior_book = chain.fv.value(items,alt,market,grid)
    assert all(prior_book[k]==v for k,v in old["original"].items() if k!="bound")
    by_group = {}
    for key in ("core","outside"):
        trades = [a for a in result["accepted"] if labels[a["event"]]==key]
        by_group[key] = dict(n=len(trades),net=sum(a["net"] for a in trades),
                             win=sum(a["net"]>0 for a in trades))
    cap = ceiling(items,core,market,grid,old)
    assert result["end"]<=cap["end"] and result["highest"]<=cap["peak"]
    return dict(result,candidates=len(items),status=labels,counts=dict(Counter(labels.values())),
                breakdown=by_group,prior=old["original"],versus_pool=chain.effect(prior_book,result,set()),
                ceiling=cap)


def evaluate(name,inputs,before,exe):
    base,original,book,market,grid = inputs
    meta = match.links(base,book)
    assert not meta["absent"]
    core = set(meta["mapping"].values())
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    groups = dict(chain.cc.groups(book["tickets"]))
    paired = {t["event"] for t in groups["matched"]}
    assert all({t["event"] for t in groups[k]}==paired for k in ("random1","random2"))
    accounts = {k:account(items,core,alt,market,grid,before[k],exe) for k,items in groups.items()}
    take = accounts["all"]
    old = original["all"]
    mapped = [dict(r,event=meta["mapping"][r["event"]]) for r in old["accepted"]]
    change = chain.effect(dict(old,accepted=mapped),take,set(take["status"])-core)
    assert change["net"]==take["breakdown"]["outside"]["net"]
    if name=="recent":
        k = meta["mapping"][match.mid.mixed.ETH]
        meta["eth"] = dict(event=k,status=take["status"][k],
                           net=next((v["net"] for v in take["accepted"] if v["event"]==k),None))
    print(name,len(core),take["counts"],round(take["end"],2),round(take["ceiling"]["end"],2),flush=True)
    return dict(meta,accounts=accounts,versus_core=change,original_end=old["end"])


def main(root):
    from . import mac_reserve_bound as bound
    out = root/"okx26-mac-reserve-core.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = prior.baseline()
    before = p.archive(history.FILE,history.SHA)
    assert all(result[k]==before[k] for k in ("versions","risk","costs"))
    assert before["sources"]["mac_winner_budget.py"]==o.sha(Path(upper.__file__))
    assert before["hindsight_only"] and before["round_up"]==upper.ROUND_UP
    result["inputs"].append(history.SHA)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,bound.__file__,upper.__file__,
        match.__file__,match.paid.__file__,match.paid.limit.__file__,history.__file__,prior.__file__])})
    result["swift_version"] = subprocess.check_output(["swiftc","--version"],text=True)
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),before["periods"][name],exe)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

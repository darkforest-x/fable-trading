"""Wait for first-target settlement on the funded parent before filling a second slot.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_paid_second <directory>
This filters admissions only. Settlement, collateral and fees come from the
unchanged Nautilus receipts and allocator. Each matched clock uses its own
earlier actual account state. Re-run selection on adverse receipts too.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_opposing_stop as origin
from . import mac_second_limit as limit
from . import observe as o

RULE = Path(__file__).with_name("radar")/"MacPaidSecond.swift"
PAID = ("flat","second")


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacPaidSecond.Message].self, from: data)
var account = MacPaidSecond()
let decisions = rows.compactMap { account.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(decisions))
""")
    exe = tmp/"funding"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def first(t):
    a, = [v for v in t["legs"] if v["key"].endswith("/0")]
    assert t["i"]<a["j"]<=t["last"]==max(v["j"] for v in t["legs"])
    return a


def messages(items):
    """Retire at the full exit. Credit a first limit only after offers on the same close."""
    rows = []
    for t in sorted(items,key=limit.order):
        data = dict(event=t["event"],symbol=t["symbol"])
        rows.append(dict(data,kind=1,at=t["i"]))
        rows.append(dict(data,kind=0,at=t["last"]))
        leg = first(t)
        if leg["reason"]==4:
            rows.append(dict(data,kind=2,at=leg["j"]))
    return sorted(rows,key=lambda v:(v["at"],v["kind"]))


def observe(items):
    """Inspect only previously admitted parents and receipts strictly before the current quote."""
    held,decisions = {},{}
    for t in sorted(items,key=limit.order):
        s,i,k = t["symbol"],t["i"],t["event"]
        assert k not in decisions
        held = {sym:u for sym,u in held.items() if u["last"]>i}
        if s in held:
            status = "busy"
        elif len(held)==2:
            status = "capacity"
        elif held:
            leg = first(next(iter(held.values())))
            status = "second" if leg["j"]<i and leg["reason"]==4 else "reserved"
        else:
            status = "flat"
        if status in PAID:
            held[s] = t
        decisions[k] = status
    return decisions


def check(exe,rows):
    result = json.loads(subprocess.check_output([exe],input=json.dumps(rows).encode()))
    ids = [r["event"] for r in rows if r["kind"]==1]
    assert len(result)==len(ids)==len(set(ids))
    return dict(zip(ids,result))


def select(items,exe,cut=None):
    rows = messages(items)
    decisions = observe(items)
    assert check(exe,rows)==decisions
    if cut is not None:
        prefix = [r for r in rows if r["at"]<=cut]
        assert check(exe,prefix)=={t["event"]:decisions[t["event"]] for t in items if t["i"]<=cut}
    indices = [j for j,t in enumerate(items) if decisions[t["event"]] in PAID]
    counts = limit.verify(items,indices)
    assert all(counts[k]==list(decisions.values()).count(k) for k in counts)
    return decisions,[items[j] for j in indices]


def breakdown(items,account,labels):
    """Realized time and net only after funding. Two legs occupy one slot until final exit."""
    paid = {x["event"]:x["net"] for x in account["accepted"]}
    assert set(paid)=={k for k,v in labels.items() if v in PAID}
    rows = {}
    for level in PAID:
        group = [t for t in items if labels[t["event"]]==level]
        nets = [paid[t["event"]] for t in group]
        rows[level] = dict(n=len(group),win=sum(x>0 for x in nets),net=sum(nets),
            bars=sum(t["last"]-t["i"] for t in group),partial=sum(t["last"]-first(t)["j"] for t in group))
    assert abs(sum(v["net"] for v in rows.values())-account["components"]["net"])<1.e-6
    return rows


def original(items,ref):
    active,labels = {},dict(ref["skips"])
    ids = {v["event"] for v in ref["accepted"]}
    for t in sorted(items,key=limit.order):
        if t["event"] in ids:
            active = {s:z for s,z in active.items() if z>t["i"]}
            assert len(active)<2 and t["symbol"] not in active
            labels[t["event"]] = "second" if active else "flat"
            active[t["symbol"]] = t["last"]
    assert len(labels)==len(items)
    return breakdown(items,ref,labels)


def evaluate(items,ref,alt,market,grid,exe):
    assert all(t["time"]==grid[t["i"]]==grid[t["i"]-1]+o.FIVE for t in items)
    labels,accepted = select(items,exe,len(grid)//2)
    account = chain.fv.value(accepted,alt,market,grid)
    assert not account["skips"] and len(accepted)==account["trades"]
    stress = chain.cap.downside(items,alt)
    changed = []
    if any(a is not b for a,b in zip(items,stress)):
        other,chosen = select(stress,exe)
        test = c.allocate(chosen,market,grid)
        assert not test["skips"]
        changed = sorted(k for k,v in labels.items() if other[k]!=v)
        account["fixed_stress"] = account["stress"]
        account["stress"] = {k:test[k] for k in ("end","max_dd","trades")}
    account.update(candidates=len(items),counts=dict(Counter(labels.values())),status=labels,stress_changed=changed,
                   attribution=breakdown(items,account,labels),prior=original(items,ref),
                   prior_end=ref["end"],prior_dd=ref["max_dd"],impact=chain.effect(ref,account,set()))
    return account


def main(root):
    out = root/"okx26-mac-paid-second.json.gz"
    if out.exists():
        raise FileExistsError(out)
    assert c.SLOTS==2
    result,start,_ = limit.rank.m.restore(limit.rank.pool.LEDGER)
    result.update(windows=chain.WINDOWS)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,limit.__file__,
        limit.rank.__file__,limit.rank.m.__file__,limit.rank.pool.__file__,origin.__file__,origin.blocks.__file__,
        chain.__file__,chain.cc.__file__,chain.fv.__file__,chain.cap.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            book,ref,market,grid = start(name)
            alt = {chain.cap.key(t):t for t in book["alternative"]}
            groups = dict(chain.cc.groups(book["tickets"]))
            ids = {t["event"] for t in groups["matched"]}
            assert all({t["event"] for t in groups[k]}==ids for k in ("random1","random2"))
            accounts = {k:evaluate(items,ref[k],alt,market,grid,exe) for k,items in groups.items()}
            record = dict(accounts=accounts)
            origin.classify(book,ref,record)
            result["periods"][name] = record
            a = accounts["all"]
            print(name,a["counts"],round(a["max_dd"]*100,2),[round(v["end"],2) for v in accounts.values()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

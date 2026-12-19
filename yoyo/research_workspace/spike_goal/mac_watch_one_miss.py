"""Revalue the current Mac payer portfolio after one missed source allocation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_watch_one_miss <directory>
The missed ticket remains in the unaltered shadow until its original release.
No replacement or hindsight screening policy is derived from this diagnostic.
"""
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_preserve_watch as history
from . import mac_watch_payer as policy
from . import observe as o
from . import peers as p

FIELDS = ("end","max_dd","trades","win","components")


def compact(account):
    return {k:account[k] for k in FIELDS}


def omit(orders,k,market,grid):
    remaining = [t for t in orders if t["event"]!=k]
    assert len(remaining)==len(orders)-1
    account = c.allocate(remaining,market,grid)
    assert not account["skips"] and account["trades"]==len(remaining)
    return compact(account)


def scenarios(items,eligible,events,ref,alt,market,grid,exe):
    """Only missed cash flows change. The matched clocks already have independent shadows."""
    def cases(rows,adverse):
        _,orders = policy.shadow.reserve(rows,eligible,grid,exe)
        keys = {t["event"] for t in orders}
        base = c.allocate(orders,market,grid)
        assert not base["skips"]
        if adverse:
            assert all(base[k]==v for k,v in ref["stress_with_reservation"].items())
        else:
            assert base["accepted"]==ref["accepted"] and compact(base)==compact(ref)
        return {k:omit(orders,k,market,grid) if k in keys else compact(base) for k in events}
    actual = cases(items,False)
    lower = chain.cap.downside(items,alt)
    stress = actual if all(a is b for a,b in zip(lower,items)) else cases(lower,True)
    if stress is actual:
        assert all(ref[k]==v for k,v in ref["stress_with_reservation"].items())
    return {k:dict(actual[k],adverse={f:stress[k][f] for f in ("end","max_dd","trades")}) for k in events}


def evaluate(inputs,watch,paid,exe):
    base,_,broad,market,grid = inputs
    book = policy.weeks.recover(base,broad,watch["added"])
    chain.check_book(book,watch["accounts"],market,grid)
    eligible = policy.shadow.labels(book,paid["proof"])
    assert eligible==set(paid["eligible"])
    original = paid["accounts"]["all"]
    events = {r["event"]:r["net"] for r in original["accepted"]}
    assert len(events)==original["trades"]
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    results = {k:scenarios(items,eligible,events,paid["accounts"][k],alt,market,grid,exe)
               for k,items in chain.cc.groups(book["tickets"])}
    cash = results["all"]
    assert all(v["trades"]==original["trades"]-1 for v in cash.values())
    ends = {k:v["end"] for k,v in cash.items()}
    worst = min(ends,key=ends.get)
    return dict(original=original["end"],trades=len(events),cases=results,worst=worst,
                minimum=ends[worst],maximum=max(ends.values()),losses=sum(v<c.CAPITAL for v in ends.values()),
                worst_dd=max(r["max_dd"] for r in cash.values()),
                original_net=events[worst],resizing=ends[worst]-original["end"]+events[worst])


def main(root):
    out = root/"okx26-mac-watch-one-miss.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = policy.weeks.watch.prior.baseline()
    watch = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    paid = p.archive(history.SOURCE,history.SHA)
    assert paid["sources"]["mac_watch_payer.py"]==o.sha(Path(policy.__file__))
    assert paid["sources"][policy.shadow.seat.RULE.name]==o.sha(policy.shadow.seat.RULE)
    for doc in (watch,paid):
        assert all(doc[k]==result[k] for k in ("versions","risk","costs"))
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
    result["inputs"].extend([policy.weeks.SHA,history.SHA])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,policy.__file__,history.__file__,
        policy.weeks.__file__,policy.shadow.__file__,policy.shadow.seat.__file__,policy.shadow.seat.RULE,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = policy.shadow.seat.build(Path(folder))
        for name in chain.WINDOWS:
            r = evaluate(start(name),watch["periods"][name],paid["periods"][name],exe)
            result["periods"][name] = r
            print(name,r["trades"],r["losses"],round(r["minimum"],2),round(r["worst_dd"]*100,2),flush=True)
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

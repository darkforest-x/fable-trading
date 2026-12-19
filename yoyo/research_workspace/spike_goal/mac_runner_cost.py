"""Reconcile native sibling fee protection against funded Mac midpoint receipts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_runner_cost <directory>
This is ex-post cost attribution. Never deliver these outcome groups to the radar.
"""
from math import fsum, isclose
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_native_traps_capital as prior
from . import observe as o


FIELDS = ("gross","fees","friction","funding","net")
EXITS = {0:"expiry",1:"original_stop",4:"target",5:"protected_stop"}


def check(x,y):
    if not isclose(x,y,abs_tol=1e-7,rel_tol=1e-10):
        raise ValueError(f"Receipt mismatch: {x} vs {y}")


def split(ticket,paid):
    """Identify legs by native order ID. A displayed event can have a source prefix."""
    parts = {leg["key"].rsplit("/",1)[1]:leg for leg in ticket["legs"]}
    assert len(ticket["legs"])==2 and set(parts)=={"0","1"}
    a,b = parts["0"],parts["1"]
    assert a["key"].rsplit("/",1)[0]==b["key"].rsplit("/",1)[0]
    assert a["j"]<=b["j"] and (b["reason"] not in (4,5) or a["reason"]==4)
    assert paid["event"]==ticket["event"] and paid["model"]==ticket["model"]
    check(paid["units"]*ticket["risk"],paid["risk"])
    money = []
    for leg,target in zip((a,b),ticket["targets"]):
        if leg["reason"]==4:
            check(leg["exit_price"],target)
        cost = {k:leg[k]*paid["risk"]/2 for k in FIELDS}
        check(cost["gross"]-cost["fees"]-cost["friction"]-cost["funding"],cost["net"])
        money.append(cost)
    first,second = money
    check(first["net"]+second["net"],paid["net"])
    check(ticket["net_r"]*paid["risk"],paid["net"])
    x,y = ticket["targets"]
    if x==y:
        assert (a["reason"]==4)==(b["reason"]==4)
        group = "equal_target" if a["reason"]==4 else "equal_miss"
    elif a["reason"]!=4:
        group = "first_miss"
    else:
        group = EXITS[b["reason"]]
    return dict(event=paid["event"],model=paid["model"],group=group,first=first,second=second,
                net=paid["net"],same_bar=a["j"]==b["j"],reasons=[a["reason"],b["reason"]])


def totals(rows):
    a,b = [{k:fsum(r[leg][k] for r in rows) for k in FIELDS} for leg in ("first","second")]
    return dict(n=len(rows),same_bar=sum(r["same_bar"] for r in rows),first=a,second=b,
                net=fsum(r["net"] for r in rows),parent_loss=sum(r["net"]<0 for r in rows),
                parent_win=sum(r["net"]>0 for r in rows),
                second_loss=sum(r["second"]["net"]<0 for r in rows))


def audit(items,account):
    by_id = {t["event"]:t for t in items}
    assert len(by_id)==len(items)==account["candidates"]
    rows = [split(by_id[r["event"]],r) for r in account["accepted"]]
    all_rows = totals(rows)
    assert len({r["event"] for r in rows})==len(rows)==account["trades"]
    assert all_rows["parent_win"]==account["win"]
    for k in FIELDS:
        check(all_rows["first"][k]+all_rows["second"][k],account["components"][k])
    check(c.CAPITAL+all_rows["net"],account["end"])
    groups = {key:totals([r for r in rows if r["group"]==key])
              for key in sorted(set(EXITS.values())|{"equal_target","equal_miss","first_miss"})}
    paid = [r for r in rows if r["group"] in EXITS.values()]
    assert sum(g["n"] for g in groups.values())==len(rows)
    return dict(candidates=len(items),end=account["end"],max_dd=account["max_dd"],
                full=all_rows,partial=totals(paid),groups=groups,rows=rows)


def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-mac-runner-cost.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = prior.baseline()
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,prior.__file__,nt.__file__])})
    for name in chain.WINDOWS:
        book,reference,_,_,_ = opening(name)
        accounts = {label:audit(items,reference[label]) for label,items in chain.cc.groups(book["tickets"])}
        result["periods"][name] = accounts
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

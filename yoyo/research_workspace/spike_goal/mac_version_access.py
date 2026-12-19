"""Split the six-clock prior-payer ledger by the recorded Mac source version.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_version_access <directory>
Chronological results use the original economic representatives and Nautilus
receipts. Hindsight terminal budgets are independent diagnostics without a
drawdown constraint. No hindsight selections are written or used for orders.
"""
from collections import defaultdict
from math import prod
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_long_budget as budget
from . import mac_native_traps_capital as prior
from . import mac_payer_shadow as gate
from . import mac_preserve_core as exact
from . import observe as o
from . import peers as p

FAMILIES = ("V3","V4.2")


def family(event):
    """Read the original engine tag, never an outcome, underlying direction or model grade."""
    tags = [s for s in event.split("/") if s in ("V3","V4.2","V4.2-both")]
    if len(tags)!=1:
        raise ValueError(f"Ambiguous Mac version: {event}")
    return tags[0].removesuffix("-both")


def partition(items):
    groups = {k:[] for k in FAMILIES}
    seen = set()
    for t in items:
        assert t["event"] not in seen
        seen.add(t["event"])
        groups[family(t["event"])].append(t)
    return dict(full=items,**groups)


def blocks(items):
    """Split only at contractual boundaries verified flat for the actual clock."""
    by_end = defaultdict(list)
    for t in items:
        by_end[t["end_i"]].append(t)
    previous = 0
    for end,group in sorted(by_end.items()):
        assert all(previous<=t["i"]<t["last"]<=end for t in group)
        yield end,group
        previous = end


def terminal(items,paths,market,grid,actual):
    """Reconcile the compound terminal bound with one allocation of the selected receipts."""
    rows,chosen = [],[]
    segments = blocks(items) if actual else [(None,items)]
    for end,group in segments:
        signed,sizes = zip(*(paths[t["event"]] for t in group))
        top,ids,_ = exact.solve(group,signed,sizes,set())
        chosen.extend(group[i] for i in ids)
        rows.append(dict(expiry=int(grid[end]) if actual else None,n=len(group),end=top))
    total = c.CAPITAL*prod(r["end"]/c.CAPITAL for r in rows)
    account = c.allocate(chosen,market,grid)
    assert not account["skips"] and account["trades"]==len(chosen)
    exact.cost.check(total,account["end"])
    result = {k:account[k] for k in ("end","trades","win","max_dd","components")}
    if actual:
        result.update(weekly=dict(weeks=rows))
    return result


def compare(items,alt,market,grid,baseline,actual):
    groups = partition(items)
    chronological = {k:chain.fv.value(v,alt,market,grid) for k,v in groups.items()}
    assert all(baseline[k]==v for k,v in chronological["full"].items())
    paths = {t["event"]:(exact.limit.hull.signed(t,market,grid),exact.limit.rank.exposure(t,market))
             for t in items}
    estimates = {k:terminal(v,paths,market,grid,actual) for k,v in groups.items()}
    for k,r in estimates.items():
        assert chronological[k]["end"]<=r["end"]+budget.EPS
        assert r["end"]<=estimates["full"]["end"]+budget.EPS<=baseline["bound"]["end"]+2*budget.EPS
        if actual and k!="full":
            r["other_access"] = budget.necessary(r,estimates["full"])
    return dict(chronological=chronological,hindsight_only=estimates)


def evaluate(inputs,source):
    _,_,book,market,grid = inputs
    keep = gate.labels(book,source["proof"])
    paid = budget.q.pc.subset(book,keep)
    alt = {chain.cap.key(t):t for t in paid["alternative"]}
    groups = dict(chain.cc.groups(paid["tickets"]))
    assert {t["event"] for t in groups["all"]}==keep
    matched = {t["event"] for t in groups["matched"]}
    assert all({t["event"] for t in groups[k]}==matched for k in ("random1","random2"))
    return {k:compare(v,alt,market,grid,source["accounts"][k],k in ("all","matched"))
            for k,v in groups.items()}


def main(root):
    out = root/"okx26-mac-version-access.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = prior.baseline()
    funding = p.archive(gate.SOURCE,gate.SHA)
    assert {k:tuple(v) for k,v in funding["windows"].items()}==chain.WINDOWS
    assert all(funding[k]==result[k] for k in ("risk","versions","costs"))
    assert funding["sources"]["mac_prior_payer.py"]==o.sha(Path(gate.payer.__file__))
    assert funding["sources"][gate.payer.RULE.name]==o.sha(gate.payer.RULE)
    result["inputs"].append(gate.SHA)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,prior.__file__,gate.__file__,
        gate.payer.__file__,gate.payer.RULE,budget.__file__,budget.full.__file__,budget.q.pc.__file__,
        exact.__file__,exact.limit.__file__,exact.limit.hull.__file__,exact.limit.rank.__file__,
        exact.cost.__file__,chain.__file__,chain.fv.__file__,c.__file__])})
    for name in chain.WINDOWS:
        data = evaluate(start(name),funding["periods"][name]["full"])
        result["periods"][name] = data
        print(name,[(k,round(r["end"],2),r.get("other_access",{}).get("required"))
                    for k,r in data["all"]["hindsight_only"].items()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

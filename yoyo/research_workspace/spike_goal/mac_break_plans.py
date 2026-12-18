"""Leave the composite Mac ledger's M1 signals unfunded.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_break_plans <directory>
Use only existing native M2-A and M4-A receipts. Unfunded outcomes are
independent diagnostics, never cash flows and never available for selection.
"""
from collections import Counter
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_quality as q
from . import observe as o
from . import peer_cloud_capital as pc


def select(tickets):
    """Use the model recorded at the signal close, before any allocation."""
    return {t["event"] for t in tickets if not t["draw"] and t["model"] in chain.FOLLOW}


def split(items,account):
    held = {r["event"]:r for r in account["accepted"]}
    skips = dict(account["skips"])
    ids = {t["event"] for t in items}
    assert not held.keys()&skips.keys() and ids==held.keys()|skips.keys()
    booked = [t for t in items if t["event"] in held]
    assert all(abs(held[t["event"]]["net"]-held[t["event"]]["risk"]*t["net_r"])<1.e-6 for t in booked)
    return {model:dict(n=sum(t["model"]==model for t in items),
                funded=sum(t["model"]==model for t in booked),
                net=sum(held[t["event"]]["net"] for t in booked if t["model"]==model),
                hours=sum((t["last"]-t["i"])*o.FIVE/3600000 for t in booked if t["model"]==model),
                skipped=dict(Counter(skips[t["event"]] for t in items if t["model"]==model and t["event"] in skips)))
            for model in chain.FOLLOW}


def profile(book,accounts):
    groups = dict(chain.cc.groups(book["tickets"]))
    out = {}
    for label,items in groups.items():
        acc = accounts[label]
        out[label] = split(items,acc)
        assert sum(v["funded"] for v in out[label].values())==acc["trades"]
        assert abs(c.CAPITAL+sum(v["net"] for v in out[label].values())-acc["end"])<1.e-6
    evidence = {}
    for model in chain.FOLLOW:
        ids = {t["event"] for t in groups["matched"] if t["model"]==model}
        funded = {r["event"] for r in accounts["matched"]["accepted"]}&ids
        evidence[model] = dict(all=chain.costs.pairs(groups,ids) if ids else None,
                               admitted=chain.costs.pairs(groups,funded) if funded else None)
    return dict(usage=out,evidence=evidence)


def main(root):
    out = root/"okx26-mac-break-plans.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = q.load()
    assert chain.FOLLOW==("M2-A","M4-A")
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,q.__file__,chain.__file__])})
    for name in chain.WINDOWS:
        book,prior,market,grid = opening(name)
        assert all(t["model"].startswith("M1-") or t["model"] in chain.FOLLOW for t in book["tickets"])
        keep = select(book["tickets"])
        sub = pc.subset(book,keep)
        record = q.audit(name,book,prior,market,grid,keep)
        info = profile(sub,record["accounts"])
        result["periods"][name] = dict(record,**info)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

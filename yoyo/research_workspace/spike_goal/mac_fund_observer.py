"""Route the existing M1-C observations alongside the unmodified M2-A confirmations.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_fund_observer <directory>
The decision to admit M1-C never depends on the existence of a later M2-A.
The original observer-only capital path must match before adding any order.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import mac_sweep_overlap as sweep
from . import mac_union as union
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p

REF = p.ROOT/"exp-spike-mac-sweep-overlap-okx26-20261219-v1"/"okx26-mac-sweep-overlap.json.gz"
DIGEST = "6cd837b6e3df60220ba67d42f146258d1230540bc02c373f7acf8c94edc9fb1b"


def routed(base,source,events):
    """Keep existing contract representatives and their controls, regardless of later signals."""
    standalone = pc.subset(source,events)
    assert {t["event"] for t in standalone["tickets"] if not t["draw"]}==events
    extra,aliases = chain.rc.distinct(base["tickets"],standalone["tickets"])
    added = events-aliases.keys()
    assert {t["event"] for t in extra}==added
    book = dict(tickets=base["tickets"]+extra,alternative=base["alternative"]+
                [t for t in standalone["alternative"] if t["event"] in added])
    assert not chain.cp.representatives(book["tickets"])
    assert len(book["tickets"])==len({chain.cap.key(t) for t in book["tickets"]})
    return book,aliases,standalone


def disposition(a,k):
    order = next((t for t in a["accepted"] if t["event"]==k),None)
    if order is None:
        return dict(skip=dict(a["skips"])[k])
    return dict(net=order["net"],equity=order["equity"])


def outcomes(book,prior,accounts,links,copies,aliases,grid):
    tickets = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    result = {}
    for k,observer in links.items():
        first = aliases.get(observer,observer)
        second = copies.get(k,chain.PREFIX+k)
        a,b = tickets[first],tickets[second]
        assert a["symbol"]==b["symbol"] and a["time"]<=b["time"]-o.FIVE
        assert a["model"]=="M1-C" and b["model"]=="M2-A"
        def public(t):
            return {k:t[k] for k in ("event","time","price","stop","targets","net_r","legs")}
        early = disposition(accounts,first)
        late = disposition(accounts,second)
        occupied = "net" in early and a["last"]>b["i"]
        if occupied:
            assert late==dict(skip="busy")
        result[k] = dict(first=public(a),second=public(b),early=early,late=late,
                         prior=disposition(prior,second),occupied=occupied,last=int(grid[a["last"]]))
    return result


def compare(name,inputs,ref,check):
    a,_,_,_,market,grid,chart,source,watch,_,_ = inputs
    parents,aliases = mac.old.cohort(watch,chart)
    assert parents==ref["parents"] and aliases==ref["aliases"]
    base,copies = chain.extend(a,chart,parents)
    assert copies==ref["copies"]
    chain.check_book(base,ref["accounts"],market,grid)
    events = {t["event"] for t in watch["tickets"]}
    assert sorted(events)==ref["observed"]
    book,duplicates,standalone = routed(base,source,events)
    assert chain.cc.targets(standalone["tickets"])==check["payments"]
    chain.check_book(standalone,check["accounts"],market,grid)
    data = chain.measure(name,book,market,grid)
    for label,value in data["accounts"].items():
        prior = ref["accounts"][label]
        impact = chain.effect(prior,value,events-duplicates.keys())
        value.update(prior_end=prior["end"],prior_dd=prior["max_dd"],impact=impact)
    actual = data["accounts"]["all"]
    detail = outcomes(book,ref["accounts"]["all"],actual,parents,copies,duplicates,grid)
    print(name,len(events),len(duplicates),actual["impact"]["added"],round(actual["impact"]["net"],2),
          round(actual["impact"]["delta"],2),[round(v["end"],2) for v in data["accounts"].values()],
          round(actual["max_dd"]*100,2),sum(v["occupied"] for v in detail.values()),flush=True)
    return dict(data,links=detail,duplicates=duplicates,observed=sorted(events))


def main(root):
    out = root/"okx26-mac-fund-observer.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,_ = mac.load(union.ROOT,union.SHA)
    earlier = p.archive(union.ROOT/"okx26-early-mac-capital.json.gz",union.LEDGER)
    later = p.archive(mac.PRIOR,mac.MAC)
    standalone = p.archive(REF,DIGEST)
    for book in (earlier,later,standalone):
        assert all(book[k]==result[k] for k in ("risk","versions","costs"))
    result["inputs"].extend([union.LEDGER,mac.MAC,DIGEST])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,mac.__file__,sweep.__file__])})
    for name in chain.WINDOWS:
        prior = earlier if name in earlier["periods"] else later
        check = standalone["periods"][name]["groups"]["V4.2"]["total"]
        result["periods"][name] = compare(name,opening(name),prior["periods"][name],check)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

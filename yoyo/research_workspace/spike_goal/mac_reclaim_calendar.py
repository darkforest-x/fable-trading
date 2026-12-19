"""Remove one complete NY source week from both M15 reclaim accounts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_reclaim_calendar <directory>
Include the original standing positions. Each control follows its source's
week, never the randomized quote date. These dependent deletions are an
influence diagnostic, not a set of independent trials or a new policy.
"""
from collections import defaultdict
from pathlib import Path
import sys

from yoyo.monitor.monday_fib import week_window
from . import after_m1 as chain
from . import capital as c
from . import mac_reclaim_middle as mid
from . import observe as o
from . import peers as p

INPUT = p.ROOT/"exp-spike-mac-reclaim-middle-okx26-20261219-v1"/"okx26-mac-reclaim-middle.json.gz"
DIGEST = "d985f4b29df7562b7a3dd3ced6294673fc983cad9f10f18b349ee4eff6b227ff"


def blocks(items):
    """Use actual confirmation time to attribute all member legs and matched draws."""
    weeks = defaultdict(set)
    known = set()
    for t in items:
        if not t["draw"]:
            assert t["event"] not in known
            known.add(t["event"])
            week = week_window(t["time"]-o.FIVE)["week"]
            weeks[week].add(t["event"])
    assert known=={t["event"] for t in items}
    return weeks


def settle(book,excluded,market,grid):
    remaining = [t for t in book["tickets"] if t["event"] not in excluded]
    flags = {chain.cap.key(t):t for t in book["alternative"]}
    record = {}
    for label,group in chain.cc.groups(remaining):
        if label=="matched":
            keys = {t["event"] for t in group}
        if label.startswith("random"):
            assert keys=={t["event"] for t in group}
        acc = c.allocate(group,market,grid,sample_at=slice(None))
        alt = chain.cap.downside(group,flags)
        stress = acc if all(x is y for x,y in zip(group,alt)) else c.allocate(alt,market,grid)
        assert not any(t["event"] in excluded for t in acc["accepted"])
        record[label] = dict(candidates=len(group),highest=float(acc["sampled_equity"].max()),
              stress={k:stress[k] for k in ("end","trades","max_dd")},
              **{k:acc[k] for k in ("trades","win","end","max_dd","components")})
    return record


def describe(values):
    assert values
    return dict(n=len(values),improved=sum(v>1.e-6 for v in values.values()),
                worsened=sum(v< -1.e-6 for v in values.values()),worst=min(values,key=values.get),
                minimum=min(values.values()),best=max(values,key=values.get),maximum=max(values.values()))


def check(name,inputs,records):
    a,_,_,_,market,grid,weekly = inputs[:7]
    books = {}
    for label,ref in records.items():
        full,copies = chain.extend(a,weekly,ref["parents"])
        assert copies==ref["copies"]
        chain.check_book(full,ref["accounts"],market,grid)
        books[label] = full
    w = blocks(books["low"]["tickets"])
    sub = blocks(books["middle"]["tickets"])
    assert all(events<=w[week] for week,events in sub.items())
    for k in ("tickets","alternative"):
        keys = {t["event"] for t in books["middle"][k]}
        assert books["middle"][k]==[v for v in books["low"][k] if v["event"] in keys]
    output = {}
    for week,events in sorted(w.items()):
        sides = {k:settle(book,events,market,grid) for k,book in books.items()}
        delta = {k:v["end"]-sides["low"][k]["end"] for k,v in sides["middle"].items()}
        output[week] = dict(sides,removed=len(events),middle_removed=len(sub.get(week,())),delta=delta)
    summary = {k:describe({w:v["delta"][k] for w,v in output.items()}) for k in ("all","matched","random1","random2")}
    if name=="recent":
        ids = [k for k in w["2026-12-14"] if "ETH-USDT-SWAP" in k and "/M2-A/" in k]
        assert ids and all(k in sub["2026-12-14"] for k in ids)
    print(name,summary["all"],flush=True)
    return dict(weeks=output,summary=summary,original={k:{label:row["end"] for label,row in v["accounts"].items()}
                                                   for k,v in records.items()})


def main(root):
    out = root/"okx26-mac-reclaim-calendar.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = mid.mac.load(mid.union.ROOT,mid.union.SHA)
    low = p.archive(mid.prior.ROOT/"okx26-mac-cross-reclaim.json.gz",mid.prior.LEDGER)
    middle = p.archive(INPUT,DIGEST)
    assert all(low[k]==middle[k]==result[k] for k in ("risk","costs","versions"))
    assert middle["inputs"]==result["inputs"]+[mid.prior.LEDGER,mid.prior.base.LEDGER]
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([mid.prior.LEDGER,DIGEST])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,mid.__file__,mid.mac.__file__,
                             mid.prior.__file__,chain.__file__,chain.cap.__file__,c.__file__])})
    for name in chain.WINDOWS:
        records = dict(low=low["periods"][name],middle=middle["periods"][name])
        result["periods"][name] = check(name,start(name),records)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

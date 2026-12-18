"""Change the weekly follower to M2-A after an observed single-side lower sweep.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.single_m2_echo <directory>
Use only the original weekly orders and record, separately, each first 5m
close over a reference after entry, plus native 2R and final fills. The
native final is max(Monday high, post-break high times 1.05).
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import local_four_extension as single
from . import local_m1_echo as echo
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p
from . import reclaim as x
from . import single_m1_echo as prior
from . import week_inside as inside
from . import week_lower as lower

INPUT = p.ROOT/"exp-spike-single-m1-echo-okx26-20261219-v1"/"okx26-single-m1-echo.json.gz"
DIGEST = "617f8b5808f54fb52e82ab324a38bd8dd6d5b18c88d7b538ad4b1deec5a5744b"


def references(name,feeds,picks,watch,b,parents,*,clocks=("15m","5m")):
    earlier = {t["event"]:t for t in watch["tickets"] if not t["draw"]}
    weekly = {t["event"]:t for t in b["tickets"] if not t["draw"]}
    data = {}
    for j,batches in enumerate(feeds):
        for batch in batches:
            if batch["period"]!=name:
                continue
            for r in batch["rows"]:
                k = r["event"]
                if k not in parents or picks[k]!=j:
                    continue
                t,u = weekly[k],earlier[parents[k]]
                assert k not in data and u["time"]<=r["t"]==t["time"]-o.FIVE
                assert r["entry"]==t["price"] and r["side"]==1 and r["model"]=="M2-A"
                box = inside.levels(r["symbol"],batch["start"])
                assert box["ready"]<=r["t"] and r["target"]>=box["high"] and r["mid"]==box["mid"]
                assert r["levels"][1]==r["entry"]+2*(r["entry"]-r["stop"])
                assert t["targets"][1]>=box["high"] and r["levels"][2]==r["target"]
                data[k] = dict(box=box,upper=u["targets"][1],earlier=u["time"],decision=r["t"],
                               final=r["target"],at_high=r["target"]==box["high"],
                               quote=t["price"],clock=clocks[j],first=r["levels"][1])
    assert data.keys()==parents.keys()
    return data


def crossing(close,grid,t,level):
    """Use completed quotes strictly after entry. Prices on the exit bar are chart labels."""
    i,j,z = t["i"],t["last"],t["end_i"]
    assert close[i]==t["price"] and i<j<=z
    n = next((k for k in range(i+1,z+1) if close[k]>level),None)
    return dict(level=level,above=close[i]>level,first=None if n is None else int(grid[n]),
                by_last=n is not None and n<=j)


def outcome(t,ref,market,grid):
    scale = t["price"]/ref["quote"]
    close = market[t["symbol"]][0]
    first,final = echo.payment(t)
    return dict(entry=t["time"],quote=t["price"],symbol=t["symbol"],last=int(grid[t["last"]]),
                upper=crossing(close,grid,t,ref["upper"]*scale),
                midpoint=crossing(close,grid,t,ref["box"]["mid"]*scale),
                high=crossing(close,grid,t,ref["box"]["high"]*scale),
                paid_2r=first,paid_final=final,targets=t["targets"],at_high=ref["at_high"],
                paid_high=final and ref["at_high"],legs=t["legs"],net_r=t["net_r"])


def summarize(rows):
    result = dict(n=len(rows),paid_2r=sum(r["paid_2r"] for r in rows),paid_high=sum(r["paid_high"] for r in rows),
                  at_high=sum(r["at_high"] for r in rows),paid_final=sum(r["paid_final"] for r in rows),
                  net_r=sum(r["net_r"] for r in rows))
    for k in ("upper","midpoint","high"):
        wait = [r[k] for r in rows if not r[k]["above"]]
        result[k] = dict(waiting=len(wait),by_last=sum(z["by_last"] for z in wait),
                         by_expiry=sum(z["first"] is not None for z in wait))
    return result


def details(record,book,info,market,grid):
    result = {}
    for label,items in chain.cc.groups(book["tickets"]):
        a = record["accounts"][label]
        accepted = {v["event"]:v for v in a["accepted"]}
        reasons = dict(a["skips"])
        rows = {}
        for t in items:
            k = t["event"]
            ident = chain.PREFIX+k
            row = outcome(t,info[k],market,grid)
            if ident in accepted:
                row.update(status="funded",net=accepted[ident]["net"])
            else:
                row.update(status="copy" if k in record["copies"] else reasons[ident])
            rows[k] = row
        funded = [r for r in rows.values() if r["status"]=="funded"]
        assert len(funded)==a["impact"]["added"] and abs(sum(r["net"] for r in funded)-a["impact"]["net"])<1.e-6
        if label=="matched":
            matched = set(rows)
        elif label.startswith("random"):
            assert set(rows)==matched
        result[label] = dict(rows=rows,signals=summarize(list(rows.values())),funded=summarize(funded))
    return result


def main(root):
    out = root/"okx26-single-m2-echo.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = chain.load(mid.EARLY)
    _,_,books,_,_ = single.d.load()
    feeds = lower.sources(result)
    old = p.archive(INPUT,DIGEST)
    weekly = p.archive(chain.study.BASE,chain.study.PRIOR)
    feed = p.archive(*single.ll.FIXED["15m"])
    paid = p.archive(single.ll.PAID,single.ll.PAID_HASH)
    for ledger in (old,paid,weekly):
        assert all(ledger[k]==result[k] for k in ("risk","costs","versions"))
    result.update(windows=x.WINDOWS)
    result["inputs"].extend([DIGEST,single.ll.FIXED["15m"][1],single.ll.PAID_HASH])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,mid.__file__,pc.__file__,
                                echo.__file__,prior.__file__,single.__file__,single.ll.__file__,inside.__file__])})
    for name in x.WINDOWS:
        a,b,left,_,market,grid = opening(name)
        previous = old["periods"][name]
        source = books["15m"][name]
        items,tags = single.select(feed,name,source)
        watch = pc.subset(source,tags)
        assert sorted(tags)==previous["observed"]
        chain.check_book(watch,paid["periods"][name]["15m"][single.SINGLE]["tagged"]["accounts"],market,grid)
        assert echo.links(items,b["tickets"],arm=single.SINGLE)==(previous["parents"],previous["aliases"])
        comparison,copies = chain.extend(a,b,previous["parents"])
        assert copies==previous["copies"]
        chain.check_book(comparison,previous["accounts"],market,grid)
        parents,aliases = echo.links(items,b["tickets"],arm=single.SINGLE,models=("M2-A",))
        info = references(name,feeds,weekly["periods"][name]["picks"],watch,b,parents)
        record = chain.evaluate(name,a,b,left,market,grid,parents)
        stats = details(record,pc.subset(b,set(parents)),info,market,grid)
        record.update(reference=info,observed=sorted(tags),parent_count=len(set(parents.values())),
                      aliases=aliases,details=stats)
        if name=="recent":
            record["eth"] = prior.eth_tape(watch,b,record,grid)
            assert [dict(v,parent=None) for v in record["eth"]]==previous["eth"]
        result["periods"][name] = record
        print(name,record["parent_count"],stats["all"]["signals"],stats["all"]["funded"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Check frozen single-box validity before the first M15 extension crossing.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_cross_active <directory>
Each prior supplemental parent is fixed. A closed escape invalidates the box,
never a single wick. Controls follow their source; standing entries are intact.
"""
from math import isfinite
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_quality as q
from . import mac_smt_anchor as audit
from . import mac_upper_cross_capital as upper
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-upper-cross-okx26-20261219-v1"/"okx26-mac-upper-cross-capital.json.gz"
SHA = "4f072a568e93fc0ada98e3747ca02deebf65c808164897c6ab7683984fbb2eb0"
H = 4*o.QUARTER


def escape(w,close):
    """First strict same-side pair from box readiness through the opening of the wick bar."""
    at,ready = w["t"]-o.QUARTER,w["ready"]
    assert ready%H==0 and ready<=at and at%o.QUARTER==0
    assert w["upper"]>w["bottom"]>0
    previous = close(ready)
    assert isfinite(previous)
    for t in range(ready+H,at+1,H):
        value = close(t)
        assert isfinite(value)
        if max(previous,value)<w["bottom"] or min(previous,value)>w["upper"]:
            return dict(at=t,first=previous,second=value)
        previous = value
    return None


def validate(w,t,grid,market):
    sym = w["symbol"]
    assert sym==t["symbol"] and w["t"]<t["time"]-o.FIVE and w["end_i"]==t["end_i"]
    j = int(grid.searchsorted(w["ready"]))
    if w["ready"]<grid[0] or not isfinite(market[sym][0][j]):
        frame,_ = c.bars(sym,w["ready"],w["t"]-o.QUARTER)
        arr = frame.close
        def price(at):
            k = (at-w["ready"])//o.FIVE+288
            assert arr.index[k].value//1000000==at
            return float(arr.iloc[k])
    else:
        def price(at):
            k = j+(at-w["ready"])//o.FIVE
            assert grid[k]==at
            return float(market[sym][0][k])
    lost = escape(w,price)
    assert (lost is not None)==w["invalidated"]
    return dict(event=w["event"],cross=w["t"],ready=w["ready"],line=w["line"],bottom=w["bottom"],
                upper=w["upper"],inactive=w["invalidated"],lost=lost,decision=t["time"]-o.FIVE)


def evaluate(name,inputs,lo,hi,raw_cross):
    raw,_,_,_,market,grid,weekly,source = inputs[:8]
    base,copies = chain.extend(raw,weekly,lo["parents"])
    assert copies==lo["copies"]
    chain.check_book(base,lo["accounts"],market,grid)
    subset = q.pc.subset(source,set(hi["links"]))
    whole,groups = upper.add.merge(base,subset,lambda _:True,prefix=upper.PREFIX)
    assert all(hi[k]==v for k,v in groups.items())
    chain.check_book(whole,hi["accounts"],market,grid)
    items = {t["event"]:t for t in whole["tickets"] if not t["draw"]}
    lower = {chain.PREFIX+k:raw_cross["observed"][v] for k,v in lo["parents"].items() if k not in copies}
    higher = {k:hi["observed"][hi["links"][k[len(upper.PREFIX):]]] for k in hi["added"]}
    assert all(items[k]["side"]==1 for k in lower) and all(items[k]["side"]==-1 for k in higher)
    evidence = {k:validate(w,items[k],grid,market) for k,w in {**lower,**higher}.items()}
    standing = {t["event"] for t in raw["tickets"] if not t["draw"]}
    assert not standing&evidence.keys() and items.keys()==standing|evidence.keys()
    removed = {k for k,v in evidence.items() if v["inactive"]}
    result = q.audit(name,whole,hi["accounts"],market,grid,items.keys()-removed)
    detail = {}
    for direction,ids in (("lower",lower.keys()),("upper",higher.keys())):
        for active,bucket in (("active",ids-removed),("inactive",ids&removed)):
            detail[direction+"_"+active] = audit.cell(whole["tickets"],bucket)
    for label,v in result["accounts"].items():
        before = hi["accounts"][label]
        v["omitted"] = upper.base.changes(before,v,removed)
        v["vs_standing"] = chain.effect(inputs[2][label],v,evidence.keys()-removed)
    a = result["accounts"]["all"]
    print(name,len(lower),len(lower.keys()-removed),len(higher),len(higher.keys()-removed),
          a["vs_standing"]["added"],round(a["vs_standing"]["net"],2),flush=True)
    return dict(result,evidence=evidence,status=detail)


def main(root):
    out = root/"okx26-mac-cross-active.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = upper.mac.load(upper.union.ROOT,upper.union.SHA)
    hi = p.archive(SOURCE,SHA)
    lo = p.archive(upper.base.ROOT/"okx26-mac-cross-reclaim.json.gz",upper.base.LEDGER)
    prev = upper.signal.lower
    raw_cross = p.archive(prev.ROOT/"okx26-mac-first-cross-capital.json.gz",prev.LEDGER)
    assert all(hi[k]==lo[k]==raw_cross[k]==result[k] for k in ("risk","costs","versions"))
    assert upper.base.LEDGER in hi["inputs"] and prev.LEDGER in lo["inputs"]
    assert hi["windows"]==lo["windows"]==raw_cross["windows"]
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([SHA,upper.base.LEDGER,prev.LEDGER])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,upper.__file__,upper.mac.__file__,
                           upper.base.__file__,upper.add.__file__,q.__file__,audit.__file__,
                           chain.__file__,chain.fv.__file__,c.__file__])})
    for name in chain.WINDOWS:
        inputs = start(name)
        result["periods"][name] = evaluate(name,inputs,lo["periods"][name],hi["periods"][name],
                                          raw_cross["periods"][name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

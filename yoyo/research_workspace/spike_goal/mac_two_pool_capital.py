"""Test the complete H2 source against the registered broad Mac union.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_two_pool_capital <directory> <feed SHA>
Store early execution receipts once. Later periods reuse the H2 ledger intact.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_two as add
from . import mac_quality as q
from . import mac_two_confirm as shared
from . import mac_two_pool as signal
from . import observe as o
from . import peers as p


def eligible(t):
    assert t["event"].split("/",1)[0] in add.ret.ref.h.chart.ARMS
    assert t["model"]!="M2-D"
    return True


def verify_marks(book,market,grid):
    """Check every control price and actual price against the common 5m tape."""
    for t in book["tickets"]+book["alternative"]:
        assert t["symbol"] in market and t["time"]==grid[t["i"]]
        assert t["price"]==market[t["symbol"]][0][t["i"]]
        assert t["last"]<=t["end_i"]<len(grid)


def early_books(root,result,digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    older = signal.early
    source = p.archive(root/"okx26-mac-two-pool.json.gz",digest)
    assert source["inputs"]==[older.FEED,signal.SOURCE] and source["native"]["engines"]==signal.radar.ENGINES
    assert {k:tuple(v) for k,v in source["windows"].items()}==signal.history.WINDOWS
    data,result["excluded"] = older.lb.executable(source)
    prior,standing,rates = older.prior.load()
    weekly = p.archive(chain.HIST/"okx26-early-week-capital.json.gz",older.mid.EARLY)
    chart = p.archive(q.union.ROOT/"okx26-early-mac.json.gz",q.union.SHA)
    assert all(prior[k]==result[k]==weekly[k]==chart[k] for k in ("versions","costs","risk"))
    result["inputs"].extend([digest,signal.SOURCE,older.FEED,older.mid.EARLY,q.union.SHA,
                             chain.early.LEDGER,chain.early.RATES])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,nt.__file__,signal.__file__,
                 older.__file__,older.prior.__file__,older.lb.__file__,q.__file__,add.__file__,
                 add.obs.__file__,chain.cap.__file__,chain.rc.__file__,chain.cc.__file__])})
    engine = {k:result[k] for k in ("versions","risk","costs","inputs")}
    engine.update(seed=20261219,exec_sha={v.name:o.sha(v) for v in map(Path,[chain.cap.__file__,c.__file__,
                    chain.cc.__file__,chain.rc.__file__,nt.__file__])})
    result.update(engine=engine,early={})
    caches = []
    for name in signal.history.WINDOWS:
        reuse = chain.rc.actuals(chart["periods"][name],chain.rc.actuals(weekly["periods"][name],
                                  chain.rc.actuals(standing[name])))
        book,used = chain.cap.period(name,data,rates,root,engine,arms=(),reuse=reuse,partial=True,
                               windows=signal.history.WINDOWS,tradables=data["symbols"],binary_btc=True)
        book["eligible"] = older.check_quotes(data["batches"],book,name)
        print(name,book["eligible"],len(book["reused"]),flush=True)
        result["early"][name] = book
        caches.extend(used)
    return caches


def main(root,digest):
    out = root/"okx26-mac-two-pool-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = q.load()
    later = p.archive(add.H2,shared.H2)
    assert signal.SOURCE in later["inputs"] and later["period"]=="2H"
    assert all(result[k]==later[k] for k in ("versions","costs","risk"))
    result["inputs"].append(shared.H2)
    result.update(windows=chain.WINDOWS)
    caches = early_books(root,result,digest)
    assert later["sources"]["nautilus_independent.py"]==result["sources"]["nautilus_independent.py"]
    books = {**result["early"],**later["periods"]}
    assert books.keys()==chain.WINDOWS.keys()
    for name in chain.WINDOWS:
        base,ref,market,grid = opening(name)
        extra = books[name]
        verify_marks(extra,market,grid)
        data = add.compare(name,base,ref,extra,market,grid,eligible)
        for label,account in data["accounts"].items():
            account["prior_bound"] = ref[label]["bound"]["peak"]
            assert account["prior_bound"]<=account["bound"]["peak"]+1e-5
        result["periods"][name] = data
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

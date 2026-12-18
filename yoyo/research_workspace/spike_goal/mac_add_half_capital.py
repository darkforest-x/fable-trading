"""Account for the standalone Mac M30 preset in the H2-inclusive pool.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_add_half_capital <directory> <signal SHA>
Only new early contracts need execution. The archived later 30m fills retain
their original exposure, fees, controls and same-candle alternative paths.
"""
import math
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half as signal
from . import mac_add_two as add
from . import mac_two_pool_capital as pool
from . import mac_two_summer as summer
from . import observe as o
from . import peers as p

LEDGER = "4ccf77bff7363a85e0d4ff2c6643fab3a2d8dd0af3948c739f3e3ff7e4bba936"
POOL = "b3914dfe83635dddbecba7b75e76ec99e2018c77a28821897cc1467a616b3fe4"
PREFIX = "M30/"


def load():
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,opening = pool.q.load()
    first = p.archive(summer.SOURCE,POOL)
    latest = p.archive(add.H2,pool.shared.H2)
    fixed = p.archive(signal.BASE/"okx26-chart-mac-half-capital.json.gz",LEDGER)
    for entry in (first,latest,fixed):
        assert all(entry[k]==result[k] for k in ("costs","risk"))
        assert (entry if "versions" in entry else entry["engine"])["versions"]==result["versions"]
        assert (entry if "sources" in entry else entry["engine"])["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
    assert fixed["period"]=="m30" and signal.FEED==fixed["engine"]["inputs"][0]
    assert pool.shared.H2 in first["inputs"] and pool.q.DIGEST in first["inputs"]
    h2 = {**first["early"],**latest["periods"]}
    assert h2.keys()==chain.WINDOWS.keys()
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([POOL,pool.shared.H2,LEDGER,signal.FEED])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,pool.__file__,
                    pool.q.__file__,add.__file__,add.obs.__file__,nt.__file__,chain.cap.__file__,
                    chain.cc.__file__,chain.rc.__file__,chain.__file__,signal.early.__file__])})

    def restore(name):
        raw,_,market,grid = opening(name)
        ref = first["periods"][name]
        pool.verify_marks(h2[name],market,grid)
        book,meta = add.merge(raw,h2[name],pool.eligible)
        assert all(ref[k]==v for k,v in meta.items())
        chain.check_book(book,ref["accounts"],market,grid)
        return book,ref["accounts"],market,grid
    return result,restore,h2,fixed["periods"]


def early_books(root,result,h2,digest):
    earlier = signal.early
    feed = p.archive(root/"okx26-mac-add-half.json.gz",digest)
    assert feed["native"]["engines"]==signal.radar.ENGINES and feed["period"]=="m30"
    assert feed["inputs"]==[earlier.FEED,signal.FEED] and feed["chart_tab"]==signal.mac.TAB_SHA
    assert {k:tuple(v) for k,v in feed["windows"].items()}==signal.history.WINDOWS
    data,result["excluded"] = earlier.lb.executable(feed)
    prior,standing,rates = earlier.prior.load()
    weekly = p.archive(chain.HIST/"okx26-early-week-capital.json.gz",earlier.mid.EARLY)
    chart = p.archive(pool.q.union.ROOT/"okx26-early-mac.json.gz",pool.q.union.SHA)
    assert all(prior[k]==result[k]==weekly[k]==chart[k] for k in ("versions","costs","risk"))
    result["inputs"].extend([digest,earlier.FEED,earlier.mid.EARLY,pool.q.union.SHA,chain.early.LEDGER,chain.early.RATES])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[earlier.prior.__file__,earlier.lb.__file__])})
    engine = {k:result[k] for k in ("versions","risk","costs","inputs")}
    engine.update(seed=20261219,exec_sha={k:result["sources"][k] for k in ("radar_capital.py","capital.py",
                         "confirmation_capital.py","reclaim_capital.py","nautilus_independent.py")})
    result.update(engine=engine,early={})
    caches = []
    for name in signal.history.WINDOWS:
        reuse = None
        for source in (h2[name],chart["periods"][name],weekly["periods"][name],standing[name]):
            reuse = chain.rc.actuals(source,reuse)
        book,used = chain.cap.period(name,data,rates,root,engine,arms=(),reuse=reuse,partial=True,
                                    windows=signal.history.WINDOWS,tradables=data["symbols"],binary_btc=True)
        book["eligible"] = earlier.check_quotes(data["batches"],book,name)
        print(name,book["eligible"],len(book["reused"]),flush=True)
        result["early"][name] = book
        caches.extend(used)
    return caches


def btc_roundoff(a,b):
    """Two exact unit encodings of BTC. No admission field or executed price is revised."""
    assert chain.cc.contract(a)==chain.cc.contract(b) and a["symbol"]=="BTC-USDT-SWAP"
    assert all(a[k]==b[k] for k in ("i","last","risk"))
    assert len(a["legs"])==len(b["legs"])==2
    def ordered(t):
        return sorted(t["legs"],key=lambda l:l["key"].rsplit("/",1)[-1])
    for x,y in zip(ordered(a),ordered(b)):
        assert all(x[k]==y[k] for k in ("j","exit_time","reason","ambiguous","funding"))
        assert abs(x["exit_price"]-y["exit_price"])<=math.ulp(x["exit_price"])
        assert round(x["exit_price"],7)==round(y["exit_price"],7)
        assert all(abs(x[k]-y[k])<1.e-10 for k in ("gross","fees","friction","net"))
    assert abs(a["net_r"]-b["net_r"])<1.e-10
    return a["net_r"]-b["net_r"]


def audit(base,stream,aliases,copies):
    left,right = [{t["event"]:t for t in doc["tickets"] if not t["draw"]} for doc in (base,stream)]
    strict,delta = {},{}
    for k,j in copies.items():
        a,b = right[k],left[j]
        if a["symbol"]=="BTC-USDT-SWAP" and a["net_r"]!=b["net_r"]:
            delta[k] = btc_roundoff(a,b)
        else:
            strict[k] = j
    add.union.prior.verify_aliases(base,stream,aliases,strict)
    return delta


def measure(name,base,prior,source,market,grid,*,prefix=PREFIX):
    pool.verify_marks(source,market,grid)
    delta = {}
    def check(*args):
        delta.update(audit(*args))
    data = add.compare(name,base,prior,source,market,grid,pool.eligible,prefix=prefix,verify=check)
    data["btc_roundoff"] = delta
    for label,row in data["accounts"].items():
        row["prior_bound"] = prior[label]["bound"]["peak"]
        assert row["prior_bound"]<=row["bound"]["peak"]+1.e-5
    return data


def main(root,digest):
    out = root/"okx26-mac-add-half-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,restore,h2,later = load()
    caches = early_books(root,result,h2,digest)
    books = {**result["early"],**later}
    assert books.keys()==chain.WINDOWS.keys()
    for name in chain.WINDOWS:
        base,prior,market,grid = restore(name)
        result["periods"][name] = measure(name,base,prior,books[name],market,grid)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

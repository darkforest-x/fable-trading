"""Admit the independent fixed-hour M5 chart to the complete H1 union.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_five_pool_capital <directory> <feed SHA>
Replay early orders with original matching and re-use the registered later fills.
Keep both structural arms on the same clock and check all equivalent contracts.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as half
from . import mac_five_pool as signal
from . import mac_goal_pace as pace
from . import mac_slow_charts as slow
from . import mac_smt_anchor as stats
from . import mac_two_hour_capital as quote
from . import observe as o
from . import peers as p

LEDGER = "6e3e2248ac4ee313174dc3c50a8a7c7a36a1975e1a64ea09f2c1de9971abc2ba"
PREFIX = "Mac5/"


def validate(rows,book):
    """Verify the quote and every barrier before admitting an M5 contract."""
    assert all(r["arm"] in signal.five.ARMS and r["t"]%o.FIVE==0 for r in rows)
    quote.check(book,rows)
    for t in book["tickets"]+book["alternative"]:
        assert t["model"]!="M2-D" and t["event"].split("/",1)[0] in signal.five.ARMS


def prepare(root,digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,opening = slow.load()
    early = p.archive(root/"okx26-mac-five-pool.json.gz",digest)
    cached = p.archive(signal.e.EARLY/"okx26-early-history.json.gz",signal.e.SOURCE)
    later = p.archive(signal.LATE/"okx26-structure-five.json.gz",signal.FEED)
    paid = p.archive(signal.LATE/"okx26-structure-five-capital.json.gz",LEDGER)
    assert early["inputs"]==signal.INPUTS and early["native"]==later["native"]
    assert {v["monday"] for v in early["verified"]}=={True,False}
    assert early["period"]=="m5" and early["chart"]==signal.mac.TAB_SHA
    assert early["native"]["engines"]==signal.radar.ENGINES
    assert paid["seed"]==20261219 and all(paid[k]==result[k] for k in ("costs","risk"))
    assert paid["engine"]["versions"]==result["versions"] and paid["engine"]["inputs"][0]==signal.FEED
    assert paid["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
    assert [b["feed_sha"] for b in early["batches"]]==[b["feed_sha"] for b in cached["batches"]]
    assert {k:tuple(v) for d in (early,later) for k,v in d["windows"].items()}==chain.WINDOWS
    feed,removed = quote.lb.executable(dict(early,batches=early["batches"]+later["batches"]))
    prior = p.archive(pace.diag.SOURCE,pace.SOURCE)["early"]
    rates = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    result.update(early={},excluded=removed,seed=20261219,windows=chain.WINDOWS)
    result["inputs"].extend([digest,*signal.INPUTS,LEDGER,chain.early.RATES])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,slow.__file__,
           quote.__file__,quote.lb.__file__,stats.__file__,chain.__file__,half.__file__,half.add.__file__,
           chain.rc.__file__,chain.cc.__file__,chain.cap.__file__,chain.fv.__file__,c.__file__,nt.__file__])})
    result["engine"] = {k:result[k] for k in ("versions","risk","costs","seed","inputs","sources")}
    return result,opening,feed,prior,paid["periods"],rates


def main(root,digest):
    out = root/"okx26-mac-five-pool-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,feed,prior,later,rates = prepare(root,digest)
    caches = []
    for name in chain.WINDOWS:
        base,ref,market,grid,_ = opening(name)
        rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]]
        if name in prior:
            instruments = prior[name]["instruments"]
            assert {r["symbol"] for r in rows}<=instruments.keys()
            reuse = chain.rc.actuals(dict(base,instruments=instruments))
            extra,used = chain.cap.period(name,feed,rates,root,result["engine"],arms=(),windows=chain.WINDOWS,
                                  reuse=reuse,partial=True,tradables=feed["symbols"],binary_btc=True)
            caches.extend(used)
            result["early"][name] = extra
        else:
            extra = later[name]
        validate(rows,extra)
        record = half.measure(name,base,ref,extra,market,grid,prefix=PREFIX)
        added = {k[len(PREFIX):] for k in record["added"]}
        record["increment"] = stats.cell(extra["tickets"],added)
        record["source_count"] = len(rows)
        impact = record["accounts"]["all"]["impact"]
        result["periods"][name] = record
        print(name,len(rows),len(added),impact["added"],round(impact["net"],2),round(impact["delta"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

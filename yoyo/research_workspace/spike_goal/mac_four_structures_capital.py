"""Supply native H4 V4.2 plans absent from the complete Mac signal pool.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_four_structures_capital <directory> <feed SHA>
Use early quotes only for new contracts, preserve the later signed receipts,
and settle both variants in the same account with original tie priority.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as half
from . import mac_four_structures as signal
from . import mac_goal_pace as pace
from . import mac_smt_anchor as stats
from . import mac_two_hour_capital as quote
from . import observe as o
from . import peers as p

PREFIX = "H4Struct/"


def structural(book):
    """Filter both actual and matched events by the native arm, without M2-D trap rows."""
    def valid(t):
        return t["event"].split("/",1)[0] in signal.ARMS and t["model"]!="M2-D"
    return dict(accounts={},**{k:[t for t in book[k] if valid(t)] for k in ("tickets","alternative")})


def prepare(root,digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,start = pace.load()
    prior = p.archive(pace.diag.SOURCE,pace.SOURCE)
    first = p.archive(root/"okx26-mac-four-structures.json.gz",digest)
    historic = p.archive(signal.early.EARLY/"okx26-early-history.json.gz",signal.early.SOURCE)
    last = p.archive(signal.LATE/"okx26-four-retest.json.gz",signal.history.fc.FEED)
    late = p.archive(signal.LATE/"okx26-four-retest-capital.json.gz",chain.d.fr.LEDGER)
    assert first["inputs"]==[signal.early.SOURCE,signal.history.fc.FEED]
    assert first["verified_v3"]==signal.verify(historic["batches"],first["batches"])
    assert first["native"]==last["native"] and first["native"]["engines"]==signal.radar.ENGINES
    assert all(early==result[k] for k,early in (("risk",late["risk"]),("costs",late["costs"]),
                                                                      ("versions",late["engine"]["versions"])))
    assert late["engine"]["inputs"][0]==signal.history.fc.FEED
    assert late["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
    assert {k:tuple(v) for batch in (first,last) for k,v in batch["windows"].items()}==chain.WINDOWS
    rates = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    feed,removed = quote.lb.executable(dict(first,batches=first["batches"]+last["batches"]))
    for b in feed["batches"]:
        b["rows"] = [r for r in b["rows"] if r["arm"] in signal.ARMS]
    result.update(early={},excluded=removed,seed=20261219,windows=chain.WINDOWS)
    result["inputs"].extend([digest,signal.early.SOURCE,signal.history.fc.FEED,chain.d.fr.LEDGER,chain.early.RATES])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,pace.__file__,stats.__file__,
         quote.__file__,quote.lb.__file__,half.__file__,half.add.__file__,chain.__file__,chain.cap.__file__,
         chain.cc.__file__,chain.rc.__file__,chain.fv.__file__,c.__file__,nt.__file__])})
    engine = {k:result[k] for k in ("versions","risk","costs","seed","inputs","sources")}
    result["engine"] = engine
    return result,start,feed,prior["early"],late["periods"],rates


def main(root,digest):
    out = root/"okx26-mac-four-structures-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,feed,early,late,rates = prepare(root,digest)
    caches = []
    for name in chain.WINDOWS:
        base,ref,market,grid = start(name)
        rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]]
        if name in early:
            instruments = early[name]["instruments"]
            assert {r["symbol"] for r in rows}<=instruments.keys()
            reuse = chain.rc.actuals(dict(base,instruments=instruments))
            extra,used = chain.cap.period(name,feed,rates,root,result["engine"],arms=(),windows=chain.WINDOWS,
                                    reuse=reuse,partial=True,tradables=feed["symbols"],binary_btc=True)
            caches.extend(used)
            result["early"][name] = extra
        else:
            extra = structural(late[name])
        quote.check(extra,rows)
        data = half.measure(name,base,ref,extra,market,grid,prefix=PREFIX)
        added = {k[len(PREFIX):] for k in data["added"]}
        data["increment"] = stats.cell(extra["tickets"],added)
        data["source_count"] = len(rows)
        a = data["accounts"]["all"]
        result["periods"][name] = data
        print(name,len(rows),len(added),a["impact"]["added"],round(a["impact"]["net"],2),
              round(a["impact"]["delta"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

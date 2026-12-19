"""Price new chart opportunities apart from the standing Mac portfolio.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_monday_hour_capital <directory> <feed SHA>
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import mac_monday_hour as signal
from . import mac_native_traps_capital as prior
from . import observe as o
from . import peers as p

quote = day.m.slow.hour.quote


def prepare(root,digest,slug,module,prefix):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,start = prior.baseline()
    raw = p.archive(root/("okx26-"+slug+".json.gz"),digest)
    assert raw["native"]["engines"]==signal.radar.ENGINES
    assert raw["sources"][Path(module.__file__).name]==o.sha(Path(module.__file__))
    assert {k:tuple(v) for k,v in raw["windows"].items()}==chain.WINDOWS
    feed,excluded = quote.lb.executable(raw)
    for b in feed["batches"]:
        for r in b["rows"]:
            r["event"] = prefix+r["event"]
            assert r["entry_time"]==r["t"]+o.FIVE<r["expires"]
            assert r["model"] in ("M2-A","M4-A") or r["model"].startswith("M1-")
    old,_,books,fees,rolling = chain.d.load()
    assert all(old[k]==result[k] for k in ("risk","costs","versions"))
    early = p.archive(day.pace.diag.SOURCE,day.pace.SOURCE)["early"]
    rates = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    result["inputs"].extend([digest,chain.early.RATES,day.pace.SOURCE,*old["inputs"]])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,module.__file__,signal.__file__,
             quote.__file__,quote.lb.__file__,prior.__file__,chain.uc.__file__,chain.d.__file__,nt.__file__])})
    result.update(seed=20261219,receipts={},excluded=excluded)
    result["engine"] = {k:result[k] for k in ("versions","risk","costs","seed","inputs","sources")}
    return result,start,feed,dict(early,**books["4H"]),rates,fees,rolling


def unique(book):
    aliases = chain.cp.representatives(book["tickets"])
    ids = {t["event"] for t in book["tickets"] if not t["draw"]}-set(aliases)
    return prior.seat.mid.half.add.obs.pc.subset(book,ids),aliases


def settle(root,slug,state):
    out = root/("okx26-"+slug+"-capital.json.gz")
    if out.exists():
        raise FileExistsError(out)
    result,start,feed,meta,early,fees,rolling = state
    caches = []
    for name in chain.WINDOWS:
        inputs = start(name)
        _,_,broad,market,grid = inputs
        rows = [r for batch in feed["batches"] if batch["period"]==name for r in batch["rows"]]
        rates = early if name in chain.early.history.WINDOWS else fees
        shared,common = None,set()
        if name=="recent":
            rates = rolling["funding"]
            primary = result["receipts"]["primary"]
            same = [r for r in rows if r["expires"]<=chain.uc.u.SPLIT]
            common = {r["event"] for r in same}
            original = {r["event"]:r for b in feed["batches"] if b["period"]=="primary" for r in b["rows"]}
            assert all(original[r["event"]]==r for r in same)
            lookup = {t["event"]:t for t in primary["tickets"] if not t["draw"] and t["event"] in common}
            shared = chain.uc.reuse_shared(primary,rolling,lookup,same,rates=fees)
        reuse = chain.rc.actuals(dict(broad,instruments=meta[name]["instruments"]),shared)
        book,used = chain.cap.period(name,feed,rates,root,result["engine"],arms=(),windows=chain.WINDOWS,
                    reuse=reuse,partial=True,tradables=feed["symbols"],binary_btc=True)
        caches.extend(used)
        assert common<=set(book["reused"])
        day.pace.reconcile(name,{t["event"]:t for t in book["tickets"] if not t["draw"]},
                           {r["event"]:r for r in rows},grid,market)
        prior.seat.mid.half.pool.verify_marks(book,market,grid)
        reduced,aliases = unique(book)
        prior.verify(name,reduced,[r for r in rows if r["event"] not in aliases],market,grid)
        data = prior.addition(inputs,reduced)
        data.update(standalone=prior.measure(reduced,market,grid),aliases=aliases,shared=len(common))
        result["receipts"][name] = book
        result["periods"][name] = data
        a = data["accounts"]["all"]
        print(name,len(rows),len(aliases),len(data["added"]),a["impact"]["added"],round(a["impact"]["net"],2),
              round(a["end"],2),round(a["max_dd"]*100,2),round(a["bound"]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    slug = "mac-monday-hour"
    root = Path(sys.argv[1])
    settle(root,slug,prepare(root,sys.argv[2],slug,signal,"MonH1/"))

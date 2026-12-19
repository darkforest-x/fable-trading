"""Settle the extra H12 monthly M2-A plans alongside the midpoint account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_month_two_capital <directory> <signal SHA>
Keep the existing weekly horizon. Reuse already priced identical contracts.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_middle_swing as prior
from . import mac_month_two as signal
from . import mac_two_hour_capital as quote
from . import observe as o
from . import peers as p
from . import radar


def verify(r,name):
    at = r["t"]
    start,end = chain.WINDOWS[name]
    assert start<=at<end and at%signal.STEP==0
    assert r["arm"]=="V3" and r["model"]=="M2-A" and r["side"]==1
    assert r["msb"]==at and r["plan_time"]+signal.STEP==at and r["origin"]<at
    assert r["reference"]==r["close"] and r["levels"]==radar.levels(r,r["entry"],0.)
    assert at+o.FIVE==r["entry_time"]<r["expires"]==min(end,prior.m.pace.week_window(at)["expires"])


def prepare(root,digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,start = prior.load()
    data = p.archive(root/"okx26-mac-month-two.json.gz",digest)
    assert data["period"]=="12H" and data["inputs"]==[signal.PIN]
    assert data["native"]["engines"]==radar.ENGINES
    for path in map(Path,[signal.__file__,signal.old.__file__,signal.old.BRIDGE,radar.__file__]):
        assert data["sources"][path.name]==o.sha(path)
    assert {k:tuple(v) for k,v in data["windows"].items()}==chain.WINDOWS
    feed,removed = quote.lb.executable(data)
    old,_,books,fees,rolling = chain.d.load()
    extra = p.archive(prior.mixed.FILE,prior.mixed.SHA)
    assert extra["period"]=="12H" and extra["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
    assert all(result[k]==old[k]==extra[k] for k in ("versions","costs","risk"))
    early = p.archive(prior.m.pace.diag.SOURCE,prior.m.pace.SOURCE)["early"]
    rates = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    result["inputs"].extend([digest,prior.mixed.SHA,chain.early.RATES,prior.m.pace.SOURCE,*old["inputs"]])
    result.update(seed=20261219,monthly={},excluded=removed,period="12H")
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,prior.__file__,
        nt.__file__,radar.__file__,quote.__file__,quote.lb.__file__,chain.cap.__file__,chain.d.__file__,
        chain.cc.__file__,chain.rc.__file__,chain.uc.__file__,chain.__file__,c.__file__])})
    result["engine"] = {k:result[k] for k in ("versions","risk","costs","seed","inputs","sources")}
    return result,start,feed,early,rates,books["4H"],fees,rolling,extra["monthly"]


def main(root,digest):
    out = root/"okx26-mac-month-two-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,feed,early,rates,late,fees,rolling,previous = prepare(root,digest)
    caches = []
    for name in chain.WINDOWS:
        inputs = start(name)
        _,_,broad,market,grid = inputs
        rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]]
        for r in rows:
            verify(r,name)
        meta = (early if name in early else late)[name]["instruments"]
        shared,common = None,set()
        funding = rates if name in early else fees
        if name=="recent":
            funding = rolling["funding"]
            primary = result["monthly"]["primary"]
            same = [r for r in rows if r["expires"]<=chain.WINDOWS["primary"][1]]
            earlier = {t["event"]:t for t in primary["tickets"] if not t["draw"] and t["time"]>=chain.uc.u.START+o.FIVE
                       and t["event"] in {r["event"] for r in same}}
            shared = chain.uc.reuse_shared(primary,rolling,earlier,same,rates=fees)
            common = earlier.keys()
        reuse = chain.rc.actuals(dict(broad,instruments=meta),chain.rc.actuals(previous[name],shared))
        book,used = chain.cap.period(name,feed,funding,root,result["engine"],arms=(),windows=chain.WINDOWS,
                        reuse=reuse,partial=True,tradables=feed["symbols"],binary_btc=True)
        caches.extend(used)
        assert set(common)<=set(book["reused"])
        quote.check(book,rows)
        data = prior.extension(name,inputs,book,{r["event"] for r in rows},"H12/")
        data.update(source_count=len(rows),common=len(common))
        alt = {chain.cap.key(t):t for t in book["alternative"]}
        data["standalone"] = {label:chain.fv.value(items,alt,market,grid)
                              for label,items in chain.cc.groups(book["tickets"])}
        result["monthly"][name] = book
        result["periods"][name] = data
        a = data["accounts"]["all"]
        print(name,len(rows),len(common),len(data["added"]),a["impact"]["added"],round(a["impact"]["delta"],2),
              round(a["end"],2),round(a["bound"]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

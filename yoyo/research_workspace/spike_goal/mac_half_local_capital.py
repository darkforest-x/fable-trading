"""Settle only the changed desktop V4.2 arms of the M30 local-range option.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_half_local_capital <directory> <feed SHA>
Reuse first quotes and their draws for identical contracts with the new native
score. Require all V3 signal rows and delayed entry contracts to match.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import chart_mac_half_capital as route
from . import mac_add_half_capital as prev
from . import mac_half_local as signal
from . import mac_half_summer as diag
from . import mac_two_hour_capital as quote
from . import observe as o
from . import peers as p

FIXED = "47100c5f7294b6d7106277fee1f06838a7433353186280022f44a2cb42b13a07"
ARMS = ("V4.2","V4.2-both")


def subset(book,arm):
    return {k:[t for t in book[k] if t["event"].startswith(arm+"/")] for k in ("tickets","alternative")}


def prepare(root,digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,_,books,fees,rolling = chain.d.load()
    early = p.archive(diag.SOURCE,FIXED)
    last = p.archive(signal.fixed.BASE/"okx26-chart-mac-half-capital.json.gz",prev.LEDGER)
    data = p.archive(root/"okx26-mac-half-local.json.gz",digest)
    first,second = signal.inputs()
    assert data["inputs"]==[signal.FEED,signal.fixed.FEED] and data["native"]["engines"]==signal.radar.ENGINES
    assert signal.FEED in early["inputs"] and signal.fixed.FEED in last["engine"]["inputs"]
    for doc in (early,last):
        info = doc if "versions" in doc else doc["engine"]
        assert info["versions"]==result["versions"] and all(doc[k]==result[k] for k in ("risk","costs"))
        assert info["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
    assert {k:tuple(v) for k,v in data["windows"].items()}==chain.WINDOWS
    old = first["batches"]+second["batches"]
    assert len(old)==len(data["batches"])
    for a,b in zip(old,data["batches"]):
        signal.check(a,b)
    funding = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    result.update(windows=chain.WINDOWS,seed=20261219,period="m30",fixed_hour=False)
    result["inputs"].extend([FIXED,prev.LEDGER,signal.FEED,signal.fixed.FEED,digest,chain.early.RATES])
    result["sources"] = {v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,prev.__file__,nt.__file__,
                              route.__file__,quote.__file__,route.lb.__file__,route.h.__file__,chain.__file__,chain.cap.__file__,
                              chain.cc.__file__,chain.rc.__file__,c.__file__,chain.fv.__file__,chain.mk.__file__])}
    eligible,result["excluded"] = route.lb.executable(data)
    donors = {**early["early"],**last["periods"]}
    for name,source in donors.items():
        # The unchanged weekly stream needs no extra execution.
        orders = [r for b in eligible["batches"] if b["period"]==name for r in b["rows"] if r["arm"]=="V3"]
        quote.check(subset(source,"V3"),orders)
    for b in eligible["batches"]:
        b["rows"] = [r for r in b["rows"] if r["arm"] in ARMS]
    return result,eligible,donors,funding,fees,rolling,books


def audit(before,after,rows):
    quote.check(after,rows)
    prior = {t["event"]:t for t in before["tickets"] if not t["draw"]}
    same = {t["event"] for t in after["tickets"] if not t["draw"] and t["event"] in prior
            and chain.cc.contract(t)==chain.cc.contract(prior[t["event"]])}
    assert same<=set(after["reused"])
    for part in ("tickets","alternative"):
        def held(book):
            return {chain.cap.key(t):t for t in book[part] if t["event"] in same}
        assert held(before)==held(after)
    return sorted(same)


def evaluate(name,old,book,market,grid):
    for arm in ARMS:
        base,actual = subset(old,arm),subset(book,arm)
        if arm in old["accounts"]:
            chain.check_book(base,old["accounts"][arm],market,grid)
        before = chain.measure(name,base,market,grid)
        now = chain.measure(name,actual,market,grid)
        book.setdefault("prior",{})[arm] = before
        book.setdefault("paired",{})[arm] = now["paired"]
        book["accounts"][arm] = now["accounts"]
        a = now["accounts"]["all"]
        print(name,arm,round(before["accounts"]["all"]["end"],2),a["candidates"],a["trades"],a["win"],
              [round(v["end"],2) for v in now["accounts"].values()],round(a["max_dd"]*100,2),flush=True)


def main(root,digest):
    out = root/"okx26-mac-half-local-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,feed,donors,funding,fees,rolling,books = prepare(root,digest)
    engine = {k:result[k] for k in ("risk","costs","seed","versions","inputs")}
    engine.update(exec_sha={k:result["sources"][k] for k in ("radar_capital.py","capital.py",
                       "reclaim_capital.py","confirmation_capital.py","nautilus_independent.py")})
    result.update(engine=engine)
    caches = []
    for name in chain.WINDOWS:
        old = donors[name]
        rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]]
        donor,changed = route.priority_view(old,rows)
        past = name in signal.fixed.history.WINDOWS
        rates,shared,common = funding if past else fees,None,set()
        if name=="recent":
            rates = rolling["funding"]
            shared,common = route.h.rolling_reuse(result["periods"]["primary"],feed,rolling,fees)
        if not past:
            shared = chain.rc.actuals(books["15m"][name],shared)
        reuse = route.h.same_cohort(donor,chain.rc.actuals(old,shared))
        book,used = chain.cap.period(name,feed,rates,root,engine,arms=(),reuse=reuse,windows=chain.WINDOWS,
                                    partial=True,tradables=feed["symbols"],binary_btc=True)
        caches.extend(used)
        assert common<=set(book["reused"])
        book.update(score_changes=changed,unchanged=audit(donor,book,rows))
        union = dict(instruments=chain.instruments(old,book))
        if past:
            market,grid = chain.old.market_for(name,union,funding)
        elif name=="recent":
            market,grid = chain.uc.marks(union,rolling)
        else:
            market,grid = chain.dc.market_for(name,union["instruments"],fees)
        prev.pool.verify_marks(book,market,grid)
        evaluate(name,old,book,market,grid)
        result["periods"][name] = book
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

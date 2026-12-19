"""Settle the research-only post-break short stream alongside midpoint.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_upper_recovery_capital <directory> <feed SHA>
Only delayed, executable M1-D contracts can compete with the locked account.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_middle_swing as prior
from . import mac_two_hour_capital as quote
from . import mac_upper_recovery as signal
from . import observe as o
from . import peers as p

PREFIX = "UpperRecovery/"


def verify(r,start,end,minimum):
    """Require the same M1 freshness, current quote, first target and deadline as the desk."""
    signal.check(r,start-o.QUARTER,end-o.QUARTER)
    assert r["entry_time"]==r["t"]+o.FIVE<r["expires"]<=end
    assert signal.radar.reason(r,minimum) is None
    assert r["levels"]==signal.radar.levels(r,r["entry"],minimum)==[r["stop"],r["mid"],r["low"]]


def prepare(root,digest,*,feed_name="okx26-mac-upper-recovery.json.gz"):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,opening = prior.load()
    raw = p.archive(root/feed_name,digest)
    assert raw["native"]["engines"]==signal.radar.ENGINES
    assert raw["sources"][Path(signal.__file__).name]==o.sha(Path(signal.__file__))
    assert {k:tuple(v) for k,v in raw["windows"].items()}==chain.WINDOWS
    feed,removed = quote.lb.executable(raw)
    old,_,books,fees,rolling = chain.d.load()
    assert all(result[k]==old[k] for k in ("risk","costs","versions"))
    early = p.archive(prior.m.pace.diag.SOURCE,prior.m.pace.SOURCE)["early"]
    rates = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    result["inputs"].extend([digest,chain.early.RATES,prior.m.pace.SOURCE,*old["inputs"]])
    result.update(seed=20261219,recovery={},excluded=removed)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,signal.__file__,signal.radar.__file__,
        quote.__file__,quote.lb.__file__,nt.__file__,chain.cc.__file__,chain.rc.__file__,chain.cap.__file__,
        chain.d.__file__,chain.uc.__file__,chain.fv.__file__,c.__file__])})
    result["engine"] = {k:result[k] for k in ("versions","risk","costs","seed","inputs","sources")}
    return result,opening,feed,early,rates,books["4H"],fees,rolling


def settle(root,state,*,previous=None):
    """Replay the same contract terms under either source. Reuse identical fills only."""
    result,opening,feed,early,rates,late,fees,rolling = state
    caches = []
    for name,(start,end) in chain.WINDOWS.items():
        inputs = opening(name)
        _,_,broad,market,grid = inputs
        rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]]
        for r in rows:
            verify(r,start,end,feed["minimum_stop"])
        meta = (early if name in early else late)[name]["instruments"]
        funding = rates if name in early else fees
        shared,common = None,set()
        if name=="recent":
            funding = rolling["funding"]
            primary = result["recovery"]["primary"]
            same = [r for r in rows if r["expires"]<=chain.WINDOWS["primary"][1]]
            lookup = {t["event"]:t for t in primary["tickets"] if not t["draw"] and t["time"]>=start+o.FIVE
                      and t["event"] in {r["event"] for r in same}}
            shared = chain.uc.reuse_shared(primary,rolling,lookup,same,rates=fees)
            common = set(lookup)
        if previous is not None:
            shared = chain.rc.actuals(previous[name],shared)
        reuse = chain.rc.actuals(dict(broad,instruments=meta),shared)
        book,used = chain.cap.period(name,feed,funding,root,result["engine"],arms=(),windows=chain.WINDOWS,
                    reuse=reuse,partial=True,tradables=feed["symbols"],binary_btc=True)
        caches.extend(used)
        assert common<=set(book["reused"])
        quote.check(book,rows)
        ids = {r["event"] for r in rows}
        record = prior.extension(name,inputs,book,ids,PREFIX)
        alt = {chain.cap.key(t):t for t in book["alternative"]}
        record["standalone"] = {label:chain.fv.value(ts,alt,market,grid)
                                for label,ts in chain.cc.groups(book["tickets"])}
        record.update(common=len(common),source_count=len(rows))
        result["periods"][name] = record
        result["recovery"][name] = book
        a = record["accounts"]["all"]["impact"]
        print(name,len(rows),len(common),len(record["added"]),a["added"],round(a["net"],2),round(a["delta"],2),flush=True)
    return result,caches


def main(root,digest):
    out = root/"okx26-mac-upper-recovery-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,caches = settle(root,prepare(root,digest))
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

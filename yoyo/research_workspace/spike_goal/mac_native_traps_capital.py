"""Settle M2-D native warnings offline, adding only those to the saved seat account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_native_traps_capital <directory> <feed SHA>
The existing desk and paper books still exclude this warning. Preserve same-clock
matched cohorts. For a different half-year reuse only verified economic orders.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import mac_middle_seat as seat
from . import mac_native_traps as signal
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-middle-seat-okx26-20261219-v1"/"okx26-mac-middle-seat.json.gz"
DIGEST = "3d7e5f4a422abd94f92ee78862284f1156aff520cb97bb14c20ad97ab308a742"


def baseline():
    result,start = seat.mid.load()
    prior = p.archive(SOURCE,DIGEST)
    assert seat.DIGEST in prior["inputs"]
    assert prior["sources"]["mac_middle_seat.py"]==o.sha(Path(seat.__file__))
    assert all(result[k]==prior[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in prior["windows"].items()}==chain.WINDOWS
    result["inputs"].append(DIGEST)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,seat.__file__,seat.mid.__file__,
            chain.__file__,chain.fv.__file__,chain.cp.__file__,chain.cap.__file__,chain.cc.__file__,
            chain.mk.__file__,chain.rc.__file__,day.__file__,day.m.five.stats.__file__,c.__file__])})
    def restore(name):
        raw,_,broad,market,grid = start(name)
        expected = prior["periods"][name]
        base = seat.joined(raw,broad,expected["added"])
        chain.check_book(base,expected["accounts"],market,grid)
        return base,expected["accounts"],broad,market,grid
    return result,restore


def prepare(root,digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,start = baseline()
    feed = p.archive(root/"okx26-mac-native-traps.json.gz",digest)
    assert feed["sources"]["mac_native_traps.py"]==o.sha(Path(signal.__file__))
    assert {k:tuple(v) for k,v in feed["windows"].items()}==chain.WINDOWS
    old,_,past,fees,rolling = chain.d.load()
    x = day.m.slow.hour.signal.x
    quarter = p.archive(x.l.BASE/"okx26-quarter-capital.json.gz",x.l.LEDGER)
    more = p.archive(chain.rc.WIDE,chain.rc.EXTRA)
    for data in (quarter,more):
        assert data["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
        assert data["engine"]["versions"]==result["versions"]==old["versions"]
        assert all(data[k]==old[k]==result[k] for k in ("risk","costs"))
    hourly = dict(quarter["periods"],recent=more["supplemental"])
    early = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    result["inputs"].extend([digest,*old["inputs"],x.l.LEDGER,chain.early.RATES])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[signal.__file__,chain.uc.__file__,chain.d.__file__,nt.__file__])})
    result.update(seed=20261219,receipts={})
    result["engine"] = {k:result[k] for k in ("versions","risk","costs","seed","inputs","sources")}
    return result,start,feed,early,fees,rolling,[past["4H"],past["15m"],hourly]


def copier(donors,shared):
    """Prefer complete, same-period matched cohorts over a rolling price-only copy."""
    sources = [chain.cc.copier(d) for d in donors]
    def reuse(symbol,digest,parents,offset):
        used,paid,other = set(),[],[]
        for source in [*sources,shared]:
            if source is None:
                continue
            available = {k:t for k,t in parents.items() if t["event"] not in used}
            got,alt = source(symbol,digest,available,offset)
            used.update(t["event"] for t in got)
            paid.extend(got)
            other.extend(alt)
        return paid,other
    return reuse


def verify(name,book,rows,market,grid):
    day.pace.reconcile(name,{t["event"]:t for t in book["tickets"] if not t["draw"]},
                       {r["event"]:r for r in rows},grid,market)
    assert len(rows)==len({r["event"] for r in rows})
    assert not chain.cp.representatives(book["tickets"])
    seat.mid.half.pool.verify_marks(book,market,grid)
    groups = dict(chain.cc.groups(book["tickets"]))
    assert len(groups["all"])==len(rows)
    for label in ("random1","random2"):
        assert {t["event"] for t in groups[label]}=={t["event"] for t in groups["matched"]}


def measure(book,market,grid):
    """Use the original cash and peak engines without the active-only attribution labels."""
    groups = dict(chain.cc.groups(book["tickets"]))
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    accounts = {}
    for label,items in groups.items():
        a = chain.fv.value(items,alt,market,grid)
        paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in items}
        bound = chain.mk.compute(items,paths)
        assert len(items)==len(paths) and a["highest"]<=bound["peak"]+1.e-5 and a["end"]<=bound["end"]+1.e-5
        accounts[label] = dict(a,bound=bound)
    return dict(accounts=accounts,paired=chain.study.paired_sample(groups))


def addition(inputs,extra):
    base,ref,_,market,grid = inputs
    more,copies = chain.rc.distinct(base["tickets"],extra["tickets"])
    ids = {t["event"] for t in more if not t["draw"]}
    assert ids.isdisjoint(t["event"] for t in base["tickets"])
    book = dict(tickets=base["tickets"]+more,alternative=base["alternative"]+
                [v for v in extra["alternative"] if v["event"] in ids])
    assert not chain.cp.representatives(book["tickets"])
    rec = measure(book,market,grid)
    for label,account in rec["accounts"].items():
        before = ref[label]
        account.update(impact=chain.effect(before,account,ids),prior_end=before["end"],prior_dd=before["max_dd"])
        assert account["bound"]["peak"]>=before["bound"]["peak"]-1.e-5
    return dict(rec,copies=copies,added=sorted(ids),increment=day.m.five.stats.cell(more,ids))


def main(root,digest):
    out = root/"okx26-mac-native-traps-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,feed,early,fees,rolling,donors = prepare(root,digest)
    caches = []
    for name in chain.WINDOWS:
        inputs = start(name)
        _,_,_,market,grid = inputs
        rows = [r for batch in feed["batches"] if batch["period"]==name for r in batch["rows"]]
        rates = early if name in chain.early.history.WINDOWS else fees
        shared,common = None,set()
        if name=="recent":
            rates = rolling["funding"]
            primary = result["receipts"]["primary"]
            same = [r for r in rows if r["expires"]<=chain.uc.u.SPLIT]
            common = {r["event"] for r in same}
            assert len(common)==feed["shared"]
            prior = {t["event"]:t for t in primary["tickets"] if not t["draw"] and t["event"] in common}
            shared = chain.uc.reuse_shared(primary,rolling,prior,same,rates=fees)
        reuse = copier([d[name] for d in donors if name in d],shared)
        book,used = chain.cap.period(name,feed,rates,root,result["engine"],arms=(),windows=chain.WINDOWS,
                    reuse=reuse,partial=True,tradables=feed["symbols"],binary_btc=True)
        caches.extend(used)
        assert common<=set(book["reused"])
        verify(name,book,rows,market,grid)
        data = addition(inputs,book)
        data["standalone"] = measure(book,market,grid)
        result["receipts"][name] = book
        result["periods"][name] = data
        a = data["accounts"]["all"]
        print(name,len(rows),len(book["reused"]),a["impact"]["added"],round(a["impact"]["net"],2),
              round(a["end"],2),round(a["max_dd"]*100,2),round(a["bound"]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

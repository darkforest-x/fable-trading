"""Settle the incremental daily Mac V4.2 plans in the unfiltered midpoint account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_daily_structure_capital <directory>
Use the first ranked representative per economic order, preserve its matched
controls and never treat a watching M1-C as an order.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as half
from . import mac_daily_structure as signal
from . import mac_native_traps_capital as prior
from . import mac_two_hour_capital as quote
from . import observe as o
from . import peers as p
from . import radar

DIGEST = "e732119936fd869f8003680e2c1fc59b4e2b1eedcdbfa098ba4a2916531d81df"
PREFIX = "D1/"


def prepare(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,start = prior.baseline()
    raw = p.archive(root/"okx26-mac-daily-structure.json.gz",DIGEST)
    assert raw["period"]=="1D" and raw["native"]["engines"]==radar.ENGINES
    assert raw["sources"][signal.BRIDGE.name]==o.sha(signal.BRIDGE)
    assert raw["sources"]["mac_daily_structure.py"]==o.sha(Path(signal.__file__))
    assert {k:tuple(v) for k,v in raw["windows"].items()}==chain.WINDOWS
    feed,removed = quote.lb.executable(raw)
    old,_,past,fees,rolling = chain.d.load()
    assert all(result[k]==old[k] for k in ("risk","costs","versions"))
    early = p.archive(prior.day.pace.diag.SOURCE,prior.day.pace.SOURCE)["early"]
    rates = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    result["inputs"].extend([DIGEST,chain.early.RATES,prior.day.pace.SOURCE,*old["inputs"]])
    result.update(seed=20261219,receipts={},period="1D",excluded=removed)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,chain.uc.__file__,
        half.__file__,half.add.__file__,half.pool.__file__,quote.__file__,quote.lb.__file__,chain.d.__file__,
        nt.__file__,radar.__file__,c.__file__])})
    result["engine"] = {k:result[k] for k in ("versions","risk","costs","seed","inputs","sources")}
    return result,start,feed,early,rates,past["4H"],fees,rolling


def verify(r):
    assert r["t"]%signal.STEP==0 and r["origin"]<r["t"]
    assert r["entry_time"]==r["t"]+o.FIVE<r["expires"] and r["arm"] in ("V4.2","V4.2-both")
    assert radar.reason(r,0.) is None and r["levels"]==radar.levels(r,r["entry"],0.)
    if not r["model"].startswith("M1-"):
        assert r["msb"]==r["t"]==r["plan_time"]+signal.STEP and r["reference"]==r["close"]


def combine(inputs,extra):
    base,ref,_,market,grid = inputs
    half.pool.verify_marks(extra,market,grid)
    book,meta = half.add.merge(base,extra,half.pool.eligible,prefix=PREFIX,verify=half.audit)
    assert not chain.cp.representatives(book["tickets"])
    only = {k:[t for t in v if t["event"].startswith(PREFIX)] for k,v in book.items()
            if k in ("tickets","alternative")}
    data = prior.measure(book,market,grid)
    for label,a in data["accounts"].items():
        before = ref[label]
        a.update(impact=chain.effect(before,a,set(meta["added"])),prior_end=before["end"],prior_dd=before["max_dd"])
        assert a["bound"]["peak"]>=before["bound"]["peak"]-1.e-5
    return dict(data,**meta,increment_only=prior.measure(only,market,grid))


def main(root):
    out = root/"okx26-mac-daily-structure-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,feed,early,rates,late,fees,rolling = prepare(root)
    caches = []
    for name in chain.WINDOWS:
        inputs = start(name)
        base,_,broad,_,_ = inputs
        rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]]
        for r in rows:
            verify(r)
        meta = (early if name in early else late)[name]["instruments"]
        funding = rates if name in early else fees
        shared,common = None,set()
        if name=="recent":
            funding = rolling["funding"]
            primary = result["receipts"]["primary"]
            same = [r for r in rows if r["expires"]<=chain.uc.u.SPLIT]
            common = {r["event"] for r in same}
            copied = {t["event"]:t for t in primary["tickets"] if not t["draw"] and t["event"] in common}
            assert copied.keys()==common
            shared = chain.uc.reuse_shared(primary,rolling,copied,same,rates=fees)
        reuse = chain.rc.actuals(dict(base,instruments=meta),chain.rc.actuals(dict(broad,instruments=meta),shared))
        extra,used = chain.cap.period(name,feed,funding,root,result["engine"],arms=(),windows=chain.WINDOWS,
                        reuse=reuse,partial=True,tradables=feed["symbols"],binary_btc=True)
        caches.extend(used)
        assert common<=set(extra["reused"])
        quote.check(extra,rows)
        data = combine(inputs,extra)
        result["receipts"][name] = extra
        result["periods"][name] = data
        a = data["accounts"]["all"]
        print(name,len(rows),len(common),len(data["added"]),a["impact"]["added"],round(a["end"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))

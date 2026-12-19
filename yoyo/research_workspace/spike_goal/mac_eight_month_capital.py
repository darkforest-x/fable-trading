"""Add the H8 monthly V3 M2-A and M4-A plans at the original weekly position horizon.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_eight_month_capital <directory>
Reuse identical H12 and earlier contracts
only at the same terms. The new H8 source is independent of the H12 account.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as half
from . import mac_eight_month as signal
from . import mac_middle_month as history
from . import radar
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import mac_two_hour_capital as quote
from . import observe as o
from . import peers as p

DIGEST = "c785e92a8e9a52a7e3b91f156725e2d171e8b2d117f14d4c2e6bbd413f2f53c9"
PREFIX = "H8/"


def verify(row,name):
    """Verify freshness at the H8 close and the original weekly trading cutoff."""
    at = row["t"]
    start,end = chain.WINDOWS[name]
    assert start<=at<end and at%signal.STEP==0
    assert row["arm"]=="V3" and row["model"] in ("M2-A","M4-A") and row["side"]==1
    assert row["msb"]==at and row["origin"]<at and row["reference"]==row["close"]
    assert row["entry_time"]==at+o.FIVE<row["expires"]==min(end,m.pace.week_window(at)["expires"])
    assert row["plan_time"]+signal.STEP==at and row["levels"]==radar.levels(row,row["entry"],0.)


def prepare(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,opening,template = m.restore(pool.LEDGER)
    raw = p.archive(root/"okx26-mac-eight-month.json.gz",DIGEST)
    assert raw["period"]=="8H" and raw["native"]["engines"]==signal.radar.ENGINES
    assert raw["sources"]["mac_eight_month.py"]==o.sha(Path(signal.__file__))
    assert raw["sources"][signal.BRIDGE.name]==o.sha(signal.BRIDGE)
    assert raw["symbols"]==template["symbols"] and raw["inputs"]==[signal.old.five.FEED]
    assert {k:tuple(v) for k,v in raw["windows"].items()}==chain.WINDOWS
    assert raw['sources'][signal.MONITOR.name]==o.sha(signal.MONITOR)==signal.PIN
    feed,removed = quote.lb.executable(raw)
    old,_,books,fees,rolling = chain.d.load()
    assert all(result[k]==old[k] for k in ("risk","costs","versions"))
    early = p.archive(m.pace.diag.SOURCE,m.pace.SOURCE)["early"]
    rates = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    prior = p.archive(history.FILE,history.SHA)
    assert all(result[k]==prior[k] for k in ("versions","risk","costs"))
    assert prior["period"]=="12H" and prior["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
    result["inputs"].extend([history.SHA,DIGEST,chain.early.RATES,m.pace.SOURCE,*old["inputs"]])
    result.update(seed=20261219,monthly={},excluded=removed,period="8H")
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,signal.__file__,history.__file__,radar.__file__,m.__file__,pool.__file__,
        half.__file__,half.add.__file__,m.five.stats.__file__,quote.__file__,quote.lb.__file__,nt.__file__,
        chain.__file__,chain.cc.__file__,chain.rc.__file__,chain.cap.__file__,chain.d.__file__,chain.uc.__file__,
        chain.fv.__file__,c.__file__])})
    result["engine"] = {k:result[k] for k in ("versions","risk","costs","seed","inputs","sources")}
    return result,opening,feed,early,rates,books["4H"],fees,rolling,prior["monthly"]


def main(root):
    out = root/"okx26-mac-eight-month-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,feed,early,rates,late,fees,rolling,previous = prepare(root)
    caches = []
    for name in chain.WINDOWS:
        base,ref,market,grid = opening(name)
        rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]]
        for row in rows:
            verify(row,name)
        meta = (early if name in early else late)[name]["instruments"]
        shared,common = None,set()
        funding = rates if name in early else fees
        if name=="recent":
            funding = rolling["funding"]
            primary = result["monthly"]["primary"]
            same = [r for r in rows if r["expires"]<=chain.WINDOWS["primary"][1]]
            prior = {t["event"]:t for t in primary["tickets"] if not t["draw"] and t["time"]>=chain.uc.u.START+o.FIVE
                     and t["event"] in {r["event"] for r in same}}
            shared = chain.uc.reuse_shared(primary,rolling,prior,same,rates=fees)
            common = prior.keys()
        stored = chain.rc.actuals(previous[name],shared)
        reuse = chain.rc.actuals(dict(base,instruments=meta),stored)
        extra,used = chain.cap.period(name,feed,funding,root,result["engine"],arms=(),windows=chain.WINDOWS,
                        reuse=reuse,partial=True,tradables=feed["symbols"],binary_btc=True)
        caches.extend(used)
        assert set(common)<=set(extra["reused"])
        quote.check(extra,rows)
        data = half.measure(name,base,ref,extra,market,grid,prefix=PREFIX)
        added = {k[len(PREFIX):] for k in data["added"]}
        data["increment"] = m.five.stats.cell(extra["tickets"],added)
        data["source_count"] = len(rows)
        data["common"] = len(common)
        data["head"] = sum(r["rank"]==1 for r in rows)
        alt = {chain.cap.key(t):t for t in extra["alternative"]}
        data["standalone"] = {label:chain.fv.value(items,alt,market,grid)
                              for label,items in chain.cc.groups(extra["tickets"])}
        result["monthly"][name] = extra
        result["periods"][name] = data
        a = data["accounts"]["all"]["impact"]
        print(name,len(rows),len(common),len(added),a["added"],round(a["net"],2),round(a["delta"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))

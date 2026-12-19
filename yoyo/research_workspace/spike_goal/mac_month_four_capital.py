"""Add the H12 monthly V3 M4-A stream at the original weekly position horizon.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_month_four_capital <directory>
Reuse identical contracts on verified inputs. No other new model enters the
account. Compare the actual newly admitted contribution with displacement.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as half
from . import mac_month_four as signal
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import mac_two_hour_capital as quote
from . import observe as o
from . import peers as p

DIGEST = "3348b13d4589aebade4f44cfeac3f00f3e2b345cd8c93683fc6d792e9bcba3e1"
PREFIX = "H12/"


def verify(row,name):
    """Verify freshness at the H12 close and the original weekly trading cutoff."""
    at = row["t"]
    start,end = chain.WINDOWS[name]
    assert start<=at<end and at%signal.STEP==0
    assert row["arm"]=="V3" and row["model"]=="M4-A" and row["side"]==1
    assert row["msb"]==at and row["origin"]<at and row["reference"]==row["close"]
    assert row["entry_time"]==at+o.FIVE<row["expires"]==min(end,m.pace.week_window(at)["expires"])
    assert row["levels"]==[row["stop"],row["target"],row["target"]]


def prepare(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,opening,template = m.restore(pool.LEDGER)
    raw = p.archive(root/"okx26-mac-month-four.json.gz",DIGEST)
    assert raw["period"]=="12H" and raw["native"]["engines"]==signal.radar.ENGINES
    assert raw["sources"]["mac_month_four.py"]==o.sha(Path(signal.__file__))
    assert raw["sources"][signal.BRIDGE.name]==o.sha(signal.BRIDGE)
    assert raw["symbols"]==template["symbols"] and raw["inputs"]==[signal.five.FEED]
    assert {k:tuple(v) for k,v in raw["windows"].items()}==chain.WINDOWS
    feed,removed = quote.lb.executable(raw)
    old,_,books,fees,rolling = chain.d.load()
    assert all(result[k]==old[k] for k in ("risk","costs","versions"))
    early = p.archive(m.pace.diag.SOURCE,m.pace.SOURCE)["early"]
    rates = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    result["inputs"].extend([DIGEST,chain.early.RATES,m.pace.SOURCE,*old["inputs"]])
    result.update(seed=20261219,monthly={},excluded=removed,period="12H")
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,signal.__file__,m.__file__,pool.__file__,
        half.__file__,half.add.__file__,m.five.stats.__file__,quote.__file__,quote.lb.__file__,nt.__file__,
        chain.__file__,chain.cc.__file__,chain.rc.__file__,chain.cap.__file__,chain.d.__file__,chain.uc.__file__,
        chain.fv.__file__,c.__file__])})
    result["engine"] = {k:result[k] for k in ("versions","risk","costs","seed","inputs","sources")}
    return result,opening,feed,early,rates,books["4H"],fees,rolling


def main(root):
    out = root/"okx26-mac-month-four-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,feed,early,rates,late,fees,rolling = prepare(root)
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
        reuse = chain.rc.actuals(dict(base,instruments=meta),shared)
        extra,used = chain.cap.period(name,feed,funding,root,result["engine"],arms=(),windows=chain.WINDOWS,
                        reuse=reuse,partial=True,tradables=feed["symbols"],binary_btc=True)
        caches.extend(used)
        assert set(common)<=set(extra["reused"])
        quote.check(extra,rows)
        data = half.measure(name,base,ref,extra,market,grid,prefix=PREFIX)
        added = {k[len(PREFIX):] for k in data["added"]}
        data["increment"] = m.five.stats.cell(extra["tickets"],added)
        data["source_count"] = len(rows)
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

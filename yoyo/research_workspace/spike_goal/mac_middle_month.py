"""Admit existing H12 M4-A plans to the midpoint recovery account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_middle_month <directory>
All decisions and fills already exist. Only allocation changes. Measure overlap
with funded H12 orders in the broad account after settlement, never at entry.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as half
from . import mac_month_four_capital as twelve
from . import mac_reclaim_calendar as cal
from . import observe as o
from . import peers as p

FILE = p.ROOT/"exp-spike-mac-month-four-okx26-20261219-v1"/"okx26-mac-month-four-capital.json.gz"
SHA = "be53c047645af6ad35ae9d347cb02e45276b30daa5be800d691e1734f6787fc8"
ETH = "Weekly/V3/ETH-USDT-SWAP/2026-12-14/M2-A/1797469200"


def validate(extra):
    """Admit the pin's entire M4-A source, including associated random dates."""
    ids = set()
    for t in extra["tickets"]:
        if not t["draw"]:
            assert t["model"]=="M4-A" and t["side"]==1 and t["event"].startswith("V3/")
            assert t["event"] not in ids
            ids.add(t["event"])
    assert ids=={t["event"] for t in extra["tickets"]}
    assert all(t["event"] in ids for t in extra["alternative"])
    return ids


def funded(account,added):
    return {t["event"]:t["net"] for t in account["accepted"] if t["event"] in added}


def compare(data,broad):
    """Compare ex-post cash allocations by original event, excluding all standing trades."""
    sets = []
    for row in (data,broad):
        acc = row["accounts"]["all"]
        part = funded(acc,set(row["added"]))
        assert len(part)==acc["impact"]["added"] and abs(sum(part.values())-acc["impact"]["net"])<1.e-6
        sets.append(part)
    new,prior = sets
    shared = new.keys()&prior.keys()
    return dict(broad=prior,current=new,common=sorted(shared),
                exclusive=sorted(new.keys()-shared),missed=sorted(prior.keys()-shared))


def main(root):
    out = root/"okx26-mac-middle-month.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,_ = cal.mid.mac.load(cal.mid.union.ROOT,cal.mid.union.SHA)
    full,complete,_ = twelve.m.restore(twelve.pool.LEDGER)
    old = p.archive(cal.INPUT,cal.DIGEST)
    monthly = p.archive(FILE,SHA)
    assert twelve.DIGEST in monthly["inputs"] and monthly["period"]=="12H"
    assert all(result[k]==old[k]==monthly[k]==full[k] for k in ("versions","costs","risk"))
    for engine,mod in ((old,cal.mid),(monthly,twelve)):
        assert {k:tuple(v) for k,v in engine["windows"].items()}==chain.WINDOWS
        path = Path(mod.__file__)
        assert engine["sources"][path.name]==o.sha(path)
    result["inputs"].extend([cal.DIGEST,SHA,twelve.pool.LEDGER])
    result.update(windows=chain.WINDOWS)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,cal.__file__,cal.mid.__file__,
        twelve.__file__,twelve.m.__file__,half.__file__,half.add.__file__,half.pool.__file__,c.__file__,
        chain.__file__,chain.fv.__file__,twelve.m.five.stats.__file__])})
    for name in chain.WINDOWS:
        raw,_,_,_,_,aligned,weekly = opening(name)[:7]
        _,_,market,grid = complete(name)
        assert (aligned==grid).all()
        ref = old["periods"][name]
        base,copies = chain.extend(raw,weekly,ref["parents"])
        assert copies==ref["copies"]
        chain.check_book(base,ref["accounts"],market,grid)
        extra,broad = monthly["monthly"][name],monthly["periods"][name]
        ids = validate(extra)
        assert len(ids)==broad["source_count"]
        chain.check_book(extra,broad["standalone"],market,grid)
        data = half.measure(name,base,ref["accounts"],extra,market,grid,prefix=twelve.PREFIX)
        added = {k[len(twelve.PREFIX):] for k in data["added"]}
        assert added<=ids
        data["increment"] = twelve.m.five.stats.cell(extra["tickets"],added)
        data["overlap"] = compare(data,broad)
        if name=="recent":
            before,after = [funded(d["accounts"]["all"],{ETH}) for d in (ref,data)]
            assert ETH in before
            data["eth"] = dict(before=before,after=after)
        result["periods"][name] = data
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

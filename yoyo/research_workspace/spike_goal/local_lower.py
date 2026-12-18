"""Compare M1-C eligibility and paid extensions at fixed clock and risk.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_lower <directory>
"""
from pathlib import Path
import sys

from . import capital as c
from . import demand_ablation as d
from . import lower_paid as lp
from . import observe as o
from . import peers as p
from . import reclaim as x
from . import structure_five_capital as a

PAID = p.ROOT/"exp-spike-lower-paid-okx26-20261219-v1"/"okx26-lower-paid.json.gz"
PAID_HASH = "2af74d6d996c9e8babd017fd7a7ad0734c7b58a19805d178c586c16b6702dd5e"
LOCAL = {
    "15m":("quarter","18abde758c0c03086f5a5c729c75ae1ead243bbc4e4f0415ed36589fea351d0b","96ddc5b18585a82224235a50ed8045d93ca0e071706a5dfdfc25d8b80fcc9293"),
    "5m":("five","8d3ba214f363cd9d4c97a8dd296ee3d5ed86e26082e28a79cacc04a434d47191","f203045f39cc0df4c067a97de3424977ff17fedeef75e76d08049a0a2ba43af9"),
}
FIXED = {
    "15m":(p.ROOT/"exp-spike-chart-demand-okx26-20261219-v1"/"okx26-chart-demand.json.gz",lp.QUARTER),
    "5m":(lp.FIVE/"okx26-structure-five.json.gz",a.FEED),
}


def load_local(clock,result):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    slug,digest,ledger = LOCAL[clock]
    folder = p.ROOT/f"exp-spike-local-{slug}-okx26-20261219-v1"
    feed = p.archive(folder/f"okx26-local-{slug}.json.gz",digest)
    book = p.archive(folder/f"okx26-local-{slug}-capital.json.gz",ledger)
    assert book["engine"]["inputs"][0]==digest and book["engine"]["versions"]==result["versions"]
    assert book["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
    assert all(result[k]==book[k] for k in ("risk","costs"))
    assert book["chart"]==feed["period"]=="m"+clock[:-1]
    result["inputs"].extend([digest,ledger])
    return feed,book


def clocks(feed,name,arm):
    """Distinct instrument and confirmation times, ignoring the earlier chart anchor."""
    rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]
            if r["arm"]==arm and r["model"]=="M1-C" and "levels" in r and r["swept"]]
    assert all(r["side"]==1 and r["entry_time"]==r["t"]+o.FIVE for r in rows)
    return {(r["symbol"],r["t"]) for r in rows},len(rows)


def compare(fixed,local,previous,now,name,arm):
    a0,n0 = clocks(fixed,name,arm)
    a1,n1 = clocks(local,name,arm)
    before,after = previous["tagged"],now["tagged"]
    assert n0==before["payments"]["all"]["n"] and n1==after["payments"]["all"]["n"]
    return dict(fixed=before["payments"],fixed_end={k:v["end"] for k,v in before["accounts"].items()},
                common=sorted(a0&a1),removed=sorted(a0-a1),added=sorted(a1-a0))


def main(root):
    out = root/"okx26-local-lower.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,_,_,fees,rolling = d.load()
    old = p.archive(PAID,PAID_HASH)
    assert all(result[k]==old[k] for k in ("risk","costs","versions"))
    result["inputs"].append(PAID_HASH)
    result["sources"] = {q.name:o.sha(q) for q in map(Path,[__file__,lp.__file__,c.__file__,d.__file__])}
    for clock in LOCAL:
        feed,ledger = load_local(clock,result)
        fixed = p.archive(*FIXED[clock])
        assert fixed["symbols"]==feed["symbols"] and fixed["windows"]==feed["windows"]
        result["inputs"].append(FIXED[clock][1])
        print(clock,flush=True)
        for name in x.WINDOWS:
            now = lp.period(name,feed,ledger["periods"][name],a.ARMS,fees,rolling)
            for arm,record in now.items():
                previous = old["periods"][name][clock][arm]
                record["reference"] = compare(fixed,feed,previous,record,name,arm)
            result["periods"].setdefault(name,{})[clock] = now
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

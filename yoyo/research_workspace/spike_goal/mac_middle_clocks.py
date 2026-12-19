"""Expand the existing sweep-then-midpoint M2-A supplement across weekly clocks.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_middle_clocks <directory>
Keep original M15 entries intact. Only V3 weekly M2-A plans from the full
chart union may compete for additional slots, each after the previous H1 sweep.
"""
from collections import Counter, defaultdict
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_middle_swing as prior
from . import mac_reclaim_middle as mid
from . import observe as o
from . import peers as p

PREFIX = "Clocks/"


def weekly(t):
    """Identify V3 contracts at their own confirmation time, regardless of later overlaps."""
    return (not t["draw"] and t["side"]==1 and t["model"]=="M2-A" and
            (t["event"].startswith("V3/") or "/V3/" in t["event"]))


def observe(t,by_symbol,market,grid):
    """Match the last strictly earlier M15 first crossing in the same NY market week."""
    k,s = t["event"],t["symbol"]
    at = int(grid[t["i"]-1])
    assert at==t["time"]-o.FIVE
    key = prior.m.pace.week_window(at)["week"]
    assert "/V3/"+s+"/"+key+"/M2-A/" in "/"+k
    src = [v for v in by_symbol[s,key] if v["t"]<at]
    if not src:
        return None
    w = max(src,key=lambda v:v["t"])
    assert w["ready"]<=w["t"]-o.QUARTER and w["end_i"]==t["end_i"]
    assert w["previous"]>=w["line"]>w["low"] and w["upper"]>w["bottom"]>0
    return dict(ready=w["ready"],crossing=w["t"],decision=at,bottom=w["bottom"],upper=w["upper"],
                close=float(market[s][0][t["i"]-1]),parent=w["event"])


def check(tickets,watches,market,grid,exe):
    by_symbol = defaultdict(list)
    for r in watches.values():
        by_symbol[r["symbol"],r["week"]].append(r)
    rows = {}
    for t in tickets:
        if weekly(t):
            ask = observe(t,by_symbol,market,grid)
            if ask is not None:
                rows[t["event"]] = ask
    chosen = {}
    for (k,q),v in zip(rows.items(),mid.native.invoke(exe,list(rows.values()))):
        expected = (q["upper"]+q["bottom"])/2
        assert v==(q["close"]>=expected)
        chosen[k] = dict(q,keep=v,mid=expected)
    return chosen


def main(root):
    out = root/"okx26-mac-middle-clocks.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = prior.load()
    source = mid.prior.base
    raw = p.archive(source.ROOT/"okx26-mac-first-cross-capital.json.gz",source.LEDGER)
    assert all(raw[k]==result[k] for k in ("risk","costs","versions"))
    result["inputs"].append(source.LEDGER)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,mid.__file__,mid.RULE,mid.native.__file__,
                source.__file__,prior.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as temp:
        exe = mid.build(Path(temp))
        for name in chain.WINDOWS:
            inputs = start(name)
            base,_,book,market,grid = inputs
            watches = raw["periods"][name]["observed"]
            proof = check(book["tickets"],watches,market,grid,exe)
            known = check(base["tickets"],watches,market,grid,exe)
            assert all(v["keep"] for k,v in known.items() if k.startswith(chain.PREFIX))
            assert {k for k in known if k.startswith(chain.PREFIX)}=={
                t["event"] for t in base["tickets"] if weekly(t) and t["event"].startswith(chain.PREFIX)}
            ids = {k for k,v in proof.items() if v["keep"]}
            record = prior.extension(name,inputs,book,ids,PREFIX)
            counts = Counter(k[len(PREFIX):].split("/")[0] for k in record["added"])
            result["periods"][name] = dict(record,proof=proof,added_sources=dict(counts))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

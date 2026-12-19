"""Admit the two archived local M5 streams separately into the broad Mac book.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_local_five_union <directory>
Replay the original and control accounts with the same M5 tape. Local M5 has
only three periods. Never substitute a period with the fixed-H1 source.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as half
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import mac_two_hour_capital as quote
from . import observe as o

ARMS = ("V4.2","V4.2-both")
PREFIX = "Local5/"


def separate(book,rows,arm):
    """Bind both control draws to the source ID, before identifying equivalent orders."""
    assert arm in ARMS
    chosen = {r["event"] for r in rows if r["arm"]==arm}
    assert all(k.startswith(arm+"/") for k in chosen)
    source = half.add.obs.pc.subset(book,chosen)
    assert chosen=={t["event"] for t in source["tickets"] if not t["draw"]}
    assert all(t["model"] in ("M1-A","M1-B","M1-C","M1-D","M2-A","M4-A") for t in source["tickets"])
    return dict(source,accounts={arm:{k:group[arm] for k,group in book["groups"].items()}})


def main(root):
    out = root/"okx26-mac-local-five-union.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,chart = m.restore(pool.LEDGER)
    raw,ledger = chain.ll.load_local("5m",result)
    assert chart["symbols"]==raw["symbols"] and raw["native"]["engines"]==m.five.signal.radar.ENGINES
    assert {k:tuple(v) for k,v in raw["windows"].items()}==chain.x.WINDOWS
    assert ledger["periods"].keys()==chain.x.WINDOWS.keys()
    feed,removed = quote.lb.executable(raw)
    assert removed==ledger["excluded"]
    result.update(windows=chain.x.WINDOWS,excluded=removed)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,half.__file__,half.pool.__file__,
            half.add.__file__,half.add.obs.__file__,pool.__file__,m.__file__,chain.__file__,chain.ll.__file__,
            quote.__file__,quote.lb.__file__,chain.cc.__file__,chain.fv.__file__,c.__file__])})
    for name,window in chain.x.WINDOWS.items():
        base,ref,market,grid = opening(name)
        book = ledger["periods"][name]
        assert tuple(book["window"])==window
        rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]]
        quote.check(book,rows)
        result["periods"][name] = {}
        for arm in ARMS:
            stream = separate(book,rows,arm)
            data = half.measure(name,base,ref,stream,market,grid,prefix=PREFIX)
            data["source_count"] = sum(r["arm"]==arm for r in rows)
            assert data["source_count"]==sum(len(data[k]) for k in ("added","aliases","copies"))
            a = data["accounts"]["all"]["impact"]
            print(name,arm,len(data["added"]),a["added"],round(a["net"],2),round(a["delta"],2),flush=True)
            result["periods"][name][arm] = data
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

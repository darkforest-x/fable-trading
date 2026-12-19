"""Admit only original parents also offered by H1, H2 or H4 chart clocks.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_slow_charts <directory>
Include a fast representative when an identical simultaneous hourly contract
was collapsed into it. Neither later confirmations nor future fills vote.
"""
from collections import Counter
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_hour_pool_capital as hour
from . import mac_quality as q
from . import observe as o
from . import peers as p

INPUT = p.ROOT/"exp-spike-mac-hour-pool-okx26-20261219-v1"/"okx26-mac-hour-pool-capital.json.gz"
DIGEST = "ab5a00b9ad81f8d0b292b521f49a1a0842ef0a90eb1a85cbbd1fdca9818afc7f"
H2 = hour.half.add.PREFIX
H4 = hour.four.PREFIX
H1 = hour.PREFIX


def membership(ids,parts):
    """A weekly V3 order with no prefix comes from the standing H4 chart.

    Recover shared orders via original equality of symbol, timestamp, side,
    price, barriers and expiry. Keep the previously recorded score and draws.
    """
    assert all(k.split("/",1)[0] in {"Weekly","Mac15","M30","V3","V4.2-both","H2","H4Struct","H1"} for k in ids)
    sources = {k:{"H4"} for k in ids if k.startswith("V3/")}
    for prefix,info in parts.items():
        new = set(info["added"])
        assert new=={k for k in ids if k.startswith(prefix)}
        copies = info["copies"]
        assert not copies.keys()&ids and all(k.startswith(prefix) for k in copies)
        assert set(copies.values())<=ids
        assert not info["aliases"].keys()&ids and set(info["aliases"].values())<=new|copies.keys()
        label = "H4" if prefix==H4 else prefix[:-1]
        for k in new|set(copies.values()):
            sources.setdefault(k,set()).add(label)
    return {k:sorted(v) for k,v in sorted(sources.items())}


def load():
    result,prepare,late = hour.restore()
    data = p.archive(INPUT,DIGEST)
    two = p.archive(hour.half.summer.SOURCE,hour.half.POOL)
    four = p.archive(hour.H4,hour.LEDGER)
    assert all(data[k]==result[k] for k in ("risk","costs","versions"))
    assert hour.LEDGER in data["inputs"] and hour.half.POOL in data["inputs"]
    assert {k:tuple(v) for k,v in data["windows"].items()}==chain.WINDOWS
    result.update(windows=chain.WINDOWS)
    result["inputs"].append(DIGEST)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,hour.__file__,chain.__file__,
                             chain.omit.__file__,q.__file__,q.pc.__file__,c.__file__])})
    def opening(name):
        base,_,market,grid = prepare(name)
        extra = data["early"][name] if name in data["early"] else late[name]
        ref = data["periods"][name]
        book,prior,_,_ = hour.reference(base,extra,ref,market,grid,H1)
        keys = {t["event"] for t in book["tickets"] if not t["draw"]}
        parts = {H1:ref,H2:two["periods"][name],H4:four["periods"][name]}
        return book,prior,market,grid,membership(keys,parts)
    return result,opening


def main(root):
    out = root/"okx26-mac-slow-charts.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = load()
    for name in chain.WINDOWS:
        book,prior,market,grid,sources = opening(name)
        keep = set(sources)
        omitted = {t["event"] for t in book["tickets"]}-keep
        record = q.audit(name,book,prior,market,grid,keep)
        for label,acc in record["accounts"].items():
            acc["changes"] = chain.omit.effect(prior[label],acc,omitted)
            assert acc["bound"]["peak"]<=prior[label]["bound"]["peak"]+1.e-5
        counts = Counter("+".join(v) for v in sources.values())
        carried = sum(not k.startswith(("V3/",H1,H2,H4)) for k in sources)
        print(name,carried,counts,flush=True)
        result["periods"][name] = dict(record,sources=sources,carried=carried,counts=dict(counts))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Compare confirmed Mac H1-box M15 lower sweeps with and without shared contracts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_sweep_overlap <directory>
This is conditional on an eligible M1-C. Reconstruct the tagged wick from
the original three closed 5m bars. Never treat two names as two cash gains.
"""
from collections import defaultdict
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac as mac
from . import lower_paid as paid
from . import mac_union as union
from . import observe as o
from . import peers as p
from . import radar
from . import week_lower as lower

ARMS = ("V4.2","V4.2-both")


def wick(r,bars):
    """Use raw M1-C price levels and exactly the three constituents of the sweep origin."""
    assert [b[0] for b in bars]==[r["origin"]+j*o.FIVE for j in range(3)]
    assert bars[-1][0]+o.FIVE<=r["t"] and r["model"]=="M1-C" and r["swept"] is True
    bottom = min(b[3] for b in bars)
    assert bottom*.9985==r["stop"] and r["levels"]==[r["stop"],r["mid"],r["target"]]
    high = r["target"]
    low = 2*r["mid"]-high
    line = low-.618*(high-low)
    assert 0<bottom<line<low<high
    return dict(symbol=r["symbol"],origin=r["origin"],signal=r["t"],recovery=r["recovery"],
                bottom=bottom,low=low,high=high,line=line,overshoot=(line-bottom)/line,
                width_fraction=(line-bottom)/(high-low))


def shared(left,right):
    """Report aliases separately from merely sharing the same wick or quote clock."""
    maps = []
    for items in (left,right):
        by_key = defaultdict(list)
        for t in items:
            if not t["draw"]:
                by_key[chain.cc.contract(t)].append(t)
        assert all(len(v)==1 for v in by_key.values())
        maps.append({k:v[0] for k,v in by_key.items()})
    pairs = {}
    for key in sorted(maps[0].keys()&maps[1].keys()):
        a,b = [m[key] for m in maps]
        assert all(a[k]==b[k] for k in ("net_r","last"))
        assert [v["reason"] for v in a["legs"]]==[v["reason"] for v in b["legs"]]
        pairs[a["event"]] = b["event"]
    return pairs


def period(name,batches,source,market,grid,prior):
    rows,ts,raw = {},{},{}
    alt = {chain.cap.key(t):t for t in source["alternative"]}
    for arm in ARMS:
        group = [t for t in source["tickets"] if t["model"]=="M1-C" and t["event"].startswith(arm+"/")]
        valid = [r for b in batches if b["period"]==name for r in b["rows"]
                 if r["arm"]==arm and r["model"]=="M1-C" and "levels" in r]
        records = {r["event"]:r for r in valid}
        assert len(records)==len(valid)
        keys = lower.reconcile(group,records,market,grid)
        rows[arm] = {k:r for k,r in records.items() if k in keys}
        ts[arm] = [t for t in group if t["event"] in keys]
        for k,r in rows[arm].items():
            s,at = r["symbol"],r["origin"]
            frame,_ = c.bars(s,at,at+o.QUARTER)
            candles = [(v.Index.value//1000000-o.FIVE,v.open,v.high,v.low,v.close)
                       for v in frame.tail(3).itertuples()]
            raw[k] = wick(r,candles)
    pairs = shared(*ts.values())
    origins = [{(r["symbol"],r["origin"]) for r in rec.values()} for rec in rows.values()]
    common = origins[0]&origins[1]
    groups = {}
    for arm,overlap in zip(ARMS,(set(pairs),set(pairs.values()))):
        records = rows[arm]
        items = ts[arm]
        total = paid.value(records,items,market,grid,alt)
        if prior is not None:
            assert total==prior[arm]["tagged"]
        parts = {}
        for label,keys in (("shared",overlap),("unique",records.keys()-overlap)):
            selected = [t for t in items if t["event"] in keys]
            parts[label] = paid.value(records,selected,market,grid,alt)
        for label,q in total["payments"].items():
            for k,v in q.items():
                assert abs(sum(part["payments"][label][k] for part in parts.values())-v)<1.e-8
        groups[arm] = dict(total=total,origins=len(origins[ARMS.index(arm)]),**parts)
    assert groups[ARMS[0]]["shared"]["payments"]["all"]==groups[ARMS[1]]["shared"]["payments"]["all"]
    print(name,len(pairs),len(common),[r["total"]["payments"]["all"] for r in groups.values()],flush=True)
    return dict(groups=groups,common_origins=sorted(common),shared=pairs,geometry=raw)


def main(root):
    out = root/"okx26-mac-sweep-overlap.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening,_ = union.earlier.load(union.ROOT,union.SHA)
    core = o.ROOT/"yoyo/discipline_app/native/SpikeDesktop/SpikeDesktop/Core"
    previous = p.archive(chain.ll.PAID,chain.ll.PAID_HASH)
    assert all(previous[k]==result[k] for k in ("risk","costs","versions"))
    result["inputs"].append(chain.ll.PAID_HASH)
    old = p.archive(mac.FOLDER/"okx26-early-single.json.gz",mac.FEED)
    latest,_ = lower.sources(result)
    batches = old["batches"]+latest
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,mac.__file__,paid.__file__,
                             chain.cc.__file__,union.earlier.__file__,c.__file__])})
    for engine in ("PlaybookModelV3Engine","StructureRangeEngine"):
        actual = o.sha(core/(engine+".swift"))
        assert actual==radar.ENGINES[engine]
        result["sources"][engine+".swift"] = actual
    for name in chain.WINDOWS:
        _,_,_,_,market,grid,_,source,_,_,_ = opening(name)
        prior = previous["periods"].get(name,{}).get("15m")
        assert (prior is None)==(name in chain.early.history.WINDOWS)
        result["periods"][name] = period(name,batches,source,market,grid,prior)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

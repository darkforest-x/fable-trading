"""Read closed Mac M2-D trap plans for offline research, never change desk alerts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_native_traps <directory>
Use each original chart once. The M5 V3 missing-auxiliary fallback and the
composite standing feed are not additional native clocks.
"""
from collections import Counter
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import chart_mac_half as mac
from . import mac_day_room as day
from . import observe as o
from . import peers as p
from . import radar

STEPS = {"Mac5/":1,"Mac15/":3,"M30/":6,"H1/":12,"H2/":24,"H4Struct/":48}


def verify(r,name,prefix,minimum):
    """Only a native fresh trap with known stop and final target, then one delayed quote."""
    at = r["t"]
    step = STEPS[prefix]*o.FIVE
    start,end = chain.WINDOWS[name]
    assert start<=at<end and at%step==0
    assert r["msb"]==at and r["origin"]<at and r["plan_time"]==at-step
    assert r["model"]=="M2-D" and r["side"]==-1 and r["reference"]==r["close"]
    assert r["entry_time"]==at+o.FIVE<r["expires"]==min(end,day.pace.week_window(at)["expires"])
    assert radar.reason(r,minimum) is None and r["levels"]==radar.levels(r,r["entry"],minimum)
    assert r["levels"]==[r["stop"],r["target"],r["target"]]
    assert r["arm"] in ("V3","V4.2","V4.2-both")
    assert prefix!="Mac5/" or r["arm"]!="V3"


def terms(r):
    price = r["entry"]
    digits = 10 if r["symbol"]=="PEPE-USDT-SWAP" else 7
    stop,one,two = [round(v*price/price,digits) for v in r["levels"]]
    assert stop>price and one==two
    return (r["symbol"],r["entry_time"],r["expires"],r["side"],price,stop,one,two)


def distinct(rows):
    """At each quote keep the fixed higher-score then lexical representative."""
    keep,aliases,removed = {},{},[]
    assert len(rows)==len({r["event"] for r in rows})
    for r in sorted(rows,key=lambda v:(v["entry_time"],-v["score"],v["event"])):
        key = terms(r)
        if key[-1]>=r["entry"]:
            removed.append(r["event"])
        elif key in keep:
            aliases[r["event"]] = keep[key]["event"]
        else:
            keep[key] = r
    return list(keep.values()),aliases,removed


def collect(groups,name,minimum):
    rows,counts = [],Counter()
    for prefix,j,batches in groups:
        if j is not None or prefix not in STEPS:
            continue
        for b in batches:
            if b["period"]!=name:
                continue
            for r in b["rows"]:
                if r["model"]!="M2-D":
                    continue
                counts[r.get("skip","ready")] += 1
                if "levels" not in r:
                    assert "skip" in r
                    continue
                verify(r,name,prefix,minimum)
                rows.append(dict(r,event="Trap/"+prefix+r["event"],source=prefix))
    keep,aliases,removed = distinct(rows)
    assert counts["ready"]==len(keep)+len(aliases)+len(removed)
    return dict(period=name,rows=keep,aliases=aliases,rounded_out=removed,counts=dict(counts))


def main(root):
    out = root/"okx26-mac-native-traps.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result = dict(inputs=[],sources={},windows=chain.WINDOWS,batches=[])
    groups,_ = day.feeds(result)
    assert set(STEPS)=={k for k,j,_ in groups if k and j is None}
    first = p.archive(day.m.five.signal.LATE/"okx26-structure-five.json.gz",day.m.five.signal.FEED)
    assert o.sha(mac.TAB)==mac.TAB_SHA and first["native"]["engines"]==radar.ENGINES
    assert o.sha(day.pace.payoff.q.SWIFT)==radar.ENGINES["PlaybookModelV3Engine"]
    result.update({k:first[k] for k in ("symbols","first","minimum_stop")})
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,mac.TAB,day.pace.payoff.q.SWIFT,
        day.__file__,day.pace.__file__,day.pace.payoff.__file__,radar.__file__,o.__file__,chain.__file__,c.__file__])})
    for name in chain.WINDOWS:
        b = collect(groups,name,result["minimum_stop"])
        result["batches"].append(b)
        print(name,len(b["rows"]),len(b["aliases"]),len(b["rounded_out"]),b["counts"],flush=True)
    primary,recent = [{r["event"]:r for r in b["rows"]} for b in result["batches"][-2:]]
    same = {k:v for k,v in recent.items() if v["expires"]<=chain.WINDOWS["primary"][1]}
    assert same and all(primary[k]==v for k,v in same.items())
    result["shared"] = len(same)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

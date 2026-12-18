"""Tighter diagnostic upper bound, using the original stop in the frozen ledger.

.venv/bin/python -m yoyo.research_workspace.spike_goal.protected <directory>
The first touch truncates a future excursion label. No stop price is assigned
as a fill, the entire touching bar is granted and possible losses are waived.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import capital as c
from . import expanded as e
from . import observe as o
from . import peers as p
from . import resonance as r
from . import room

SOURCE = p.ROOT / "exp-spike-m2-room-okx26-20261219-v1/okx26-room.json.gz"
DIGEST = "af15da1949e45bd1ad221e1e6ed114f27f67f614fddb06f6449538a119437ae3"


def truncate(loose, data, i, side, stop):
    """Any held fraction is bounded by its initial size and cannot survive a full stop touch."""
    entry = data[i,3]
    distance = side*(entry-stop)
    assert distance > 0
    share = min(1.,c.RISK*entry/(distance*c.CAP))
    future = data[i+1:i+1+len(loose),2 if side>0 else 1]
    assert len(future) == len(loose)
    breach = np.flatnonzero(side*(future-stop) <= 0)
    length = int(breach[0]+1) if len(breach) else len(loose)
    bounded = 1 + (loose[:length]-1)*share + 1e-12
    return bounded, share, bool(len(breach))


def period(name, base, loose, fees):
    groups = {}
    start,end = o.PERIODS[name]
    tickets = {(v["event"],v["draw"]):v for v in base["tickets"]}
    old, extra = [], []
    for s, meta in base["instruments"].items():
        if not meta["legs"]:
            continue
        left = meta["start"]
        frame, digest = c.bars(s,left,end)
        assert digest == meta["ohlc_sha256"]
        data = frame.to_numpy()
        times = np.arange(left-288*o.FIVE,end+o.FIVE,o.FIVE)
        rates = e.rates_for(fees[s]["ticks"],times)
        offset = (left-start)//o.FIVE
        for collection, target in (("original",old), ("additions",extra)):
            for v in loose[collection]:
                if v["symbol"] != s:
                    continue
                i,j = v["i"]-offset,v["end"]-offset
                assert times[i] == v["t"] and data[i,3] == v["price"]
                generous = room.room(data,rates,i,j,v["side"])
                assert generous[-1] == v["max_factor"]
                x = dict(v, original=generous)
                if collection == "original":
                    t = tickets[(v["key"],v["draw"])]
                    assert t["price"] == v["price"] and t["side"] == v["side"]
                    a,share,breach = truncate(generous,data,i,v["side"],t["stop"])
                    assert t["last"] <= v["i"]+len(a)
                    assert a[-1] >= 1 + share*c.CAP*t["risk"]/t["price"]*t["net_r"] - 1e-10
                    x.update(factors=a,share=share,hit=breach,cut=v["i"]+len(a),
                             best_after_touch=bool(generous[-1] > generous[len(a)-1] + 1e-10))
                else:
                    x.update(factors=generous)
                target.append(x)
    assert len(old) == len(tickets) and len(extra) == len(loose["additions"])
    for label,draw in (("all",0),("matched",0),("random1",1),("random2",2)):
        def select(rows):
            return [v for v in rows if v["draw"] == draw and (label=="all" or v["matches"]==2)]
        original = select(old)
        combined = original+select(extra)
        for key,rows in (("baseline",original),("combined",combined)):
            before = room.evaluate([dict(v,factors=v["original"]) for v in rows])
            assert before == loose["groups"][label][key]
            value = room.evaluate(rows)
            assert value["two_slot"] <= before["two_slot"] * (1+1e-8)
            assert c.CAPITAL*value["two_slot"] >= base["accounts"][label]["end"]
            groups.setdefault(label,{})[key] = value
        groups[label].update(hits=sum(v["hit"] for v in original),
                             later_best=sum(v["best_after_touch"] for v in original))
    evidence = [dict({k:x for k,x in v.items() if k not in ("original","factors")},
                     protected_factor=float(v["factors"][-1])) for v in old]
    return dict(groups=groups, evidence=evidence)


def main(path):
    out = path/"okx26-protected.json.gz"
    if out.exists():
        raise FileExistsError(out)
    base = p.archive(r.LEDGER/"okx26-capital.json.gz",r.INPUTS["ledger"])
    loose = p.archive(SOURCE,DIGEST)
    fees = {**c.read(p.BASE,"funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz",e.FUNDING_HASH)["added"]}
    result = dict(created=datetime.now(timezone.utc).isoformat(),input=DIGEST,capital=r.INPUTS["ledger"],
                  units="non-tradable upper multiples",periods={})
    for name in o.PERIODS:
        value = period(name,base["periods"][name],loose["periods"][name],fees)
        print(name,value["groups"],flush=True)
        result["periods"][name] = value
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

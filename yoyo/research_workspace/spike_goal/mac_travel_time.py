"""Estimate slot duration from an origin-to-signal move, independently of execution.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_travel_time <directory>
Use the closed price immediately before the origin candle and the signal close.
The projection is conditional on continued directional speed. Adverse or flat
movement contributes no acceleration. All settlement uses original receipts.
"""
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_goal_pace as pace
from . import observe as o
from . import peers as p

RULE = pace.RULE.with_name("MacTravelTime.swift")
SOURCE = p.ROOT/"exp-spike-mac-goal-pace-okx26-20261219-v1"/"okx26-mac-goal-pace.json.gz"
SHA = "0ceada0c20bfc5b59889ba6c579607adca9214ed8ac83070ffbaaabb0f1ae71e"


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let values = try JSONDecoder().decode([MacTravelTime].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(values.map { $0.eligible }))
""")
    exe = tmp/"travel"
    subprocess.run(["swiftc","-O",str(pace.RULE),str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def anchors(rows,grid,market):
    """Attach exact 5m closes at native chart opens, including pre-window origins."""
    requested = defaultdict(set)
    for r in rows.values():
        assert r["origin"]%o.FIVE==0 and r["origin"]<r["t"]
        requested[r["symbol"]].add(r["origin"])
    values,checked = {},0
    for s,stamps in sorted(requested.items()):
        uri = (o.RUNTIME/"full-history"/(s+".sqlite3")).as_uri()+"?mode=ro"
        with sqlite3.connect(uri,uri=True) as db:
            for at in sorted(stamps):
                (price,), = db.execute("SELECT c FROM candles WHERE period='5m' AND t=?",(at-o.FIVE,)).fetchall()
                assert math.isfinite(price) and price>0
                if at>=grid[0]:
                    i = (at-int(grid[0]))//o.FIVE
                    if math.isfinite(market[s][0][i]):
                        assert at==grid[i] and price==market[s][0][i]
                        checked += 1
                values[s,at] = price
    raw = json.dumps([(s,t,v) for (s,t),v in values.items()],allow_nan=False).encode()
    return values,dict(total=len(values),matched_tape=checked,sha256=hashlib.sha256(raw).hexdigest())


def query(row,window,anchor):
    return dict(plan=pace.query(row,window),origin=row["origin"],anchor=anchor)


def predict(q):
    p = q["plan"]
    move = p["side"]*(p["close"]-q["anchor"])
    span = p["expiry"]-p["signal"]-p["delay"]
    assert q["origin"]<p["signal"] and span>0 and q["anchor"]>0
    if move>0:
        travel = (p["signal"]-q["origin"])*(p["target"]-p["close"])*p["side"]/move
        span = min(span,math.ceil(travel))
    value = pace.projection(dict(p,expiry=p["signal"]+p["delay"]+span))
    return dict(value,span=span,anchor=q["anchor"],origin=q["origin"])


def main(root):
    out = root/"okx26-mac-travel-time.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = pace.load()
    sources = pace.feeds(result)
    prior = p.archive(SOURCE,SHA)
    assert all(result[k]==prior[k] for k in ("versions","inputs","risk","costs"))
    assert prior["sources"][pace.RULE.name]==o.sha(pace.RULE)
    result["inputs"].append(SHA)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,pace.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name,window in chain.WINDOWS.items():
            book,_,market,grid = opening(name)
            actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
            observed = pace.rows(name,sources,actual.keys())
            prices,proof = anchors(observed,grid,market)
            queries = [query(r,window,prices[r["symbol"],r["origin"]]) for r in observed.values()]
            choices = pace.native.invoke(exe,queries)
            values = {k:predict(q) for k,q in zip(observed,queries)}
            assert choices==[v["keep"] for v in values.values()]
            pace.reconcile(name,actual,observed,grid,market)
            before = prior["periods"][name]
            assert {k:pace.projection(q["plan"]) for k,q in zip(observed,queries)}==before["projection"]
            original = {k for k,v in before["projection"].items() if v["keep"]}
            chosen = {k for k,v in values.items() if v["keep"]}
            assert original<=chosen
            original_book = pace.payoff.pc.subset(book,original)
            chain.check_book(original_book,before["accounts"],market,grid)
            now = chain.measure(name,pace.payoff.pc.subset(book,chosen),market,grid)
            for label,a in now["accounts"].items():
                ref = before["accounts"][label]
                a.update(impact=chain.effect(ref,a,chosen-original),prior_end=ref["end"],prior_dd=ref["max_dd"])
            result["periods"][name] = dict(now,projection=values,anchors=proof,added=sorted(chosen-original))
            a = now["accounts"]["all"]
            print(name,len(chosen),len(chosen-original),a["trades"],a["win"],round(a["max_dd"]*100,2),
                  [round(v["end"],2) for v in now["accounts"].values()],round(a["bound"]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

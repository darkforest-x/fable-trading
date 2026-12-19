"""Review an opposing *current* M3 on the same coin in the complete Mac union.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_own_m3 <directory>
The weekly M15 snapshot is read at the native signal close. No peer, intrabar
price or earlier M3 remaining on the historical chart can veto a trade.
"""
from collections import Counter
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_cloud_change as old
from . import mac_goal_pace as pace
from . import observe as o
from . import peers as p
from . import week_inside as inside

RULE = Path(__file__).with_name("radar")/"MacOwnM3.swift"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let payload = FileHandle.standardInput.readDataToEndOfFile()
let asks = try JSONDecoder().decode([MacOwnM3].self,from:payload)
FileHandle.standardOutput.write(try JSONEncoder().encode(asks.map { $0.eligible }))
""")
    exe = folder/"m3"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def query(name,feed,symbol,side,at):
    """Use the last complete M15 cell following the current NY Monday, never a later one."""
    week = pace.week_window(at)
    ready = week["end"]
    q = dict(ready=ready,signal=at,direction=side,vote=".",clock=None)
    if at<ready+o.QUARTER:
        return q
    packet = feed["packets"][feed["windows"][name][week["week"]]]
    assert packet["start"]==week["start"] and ready==packet["start"]+p.DAY
    v = old.peer.decision(packet,symbol,at)
    q.update(clock=v["clock"],vote=v["self_vote"])
    assert q["clock"]==at//o.QUARTER*o.QUARTER and q["vote"] in (".","+","-")
    return q


def check(q,symbol,market,grid):
    """Independently require a weekly breakout to close outside the completed Monday."""
    vote = {".":0,"+":1,"-":-1}[q["vote"]]
    if vote:
        clock = q["clock"]
        assert q["ready"]<clock<=q["signal"]<clock+o.QUARTER
        box = inside.levels(symbol,q["ready"]-p.DAY)
        j = int(grid.searchsorted(clock))
        if clock<grid[0]:
            frame,_ = c.bars(symbol,clock-o.FIVE,clock)
            assert int(frame.index[-1].value//1000000)==clock
            close = float(frame["close"].iloc[-1])
        else:
            assert grid[j]==clock
            close = market[symbol][0][j]
        assert (close>box["high"] if vote==1 else close<box["low"])
    return vote*q["direction"]>=0


def review(name,items,feed,prior,market,grid,exe):
    queries = {t["event"]:query(name,feed,t["symbol"],t["side"],t["time"]-o.FIVE) for t in items}
    decisions = old.invoke(exe,list(queries.values()))
    assert len(items)==len(queries)
    verified = 0
    for t,granted in zip(items,decisions):
        event = t["event"]
        q = queries[event]
        assert q["signal"]==grid[t["i"]-1]
        assert granted==check(q,t["symbol"],market,grid)
        if event.startswith(chain.PREFIX) and q["clock"] is not None:
            earlier = prior[event[len(chain.PREFIX):]]
            assert q["clock"]==earlier["clock"] and q["vote"]==earlier["self_vote"]
            verified += 1
        q.update(keep=granted)
    return queries,verified


def main(root):
    out = root/"okx26-mac-own-m3.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = pace.load()
    feed = p.archive(old.old.BASE/"okx26-peer-cloud.json.gz",old.old.VOTES)
    ref = p.archive(old.old.BASE/"okx26-peer-cloud-capital.json.gz",old.old.ACCOUNTS)
    assert all(result[k]==ref[k] for k in ("versions","risk","costs"))
    assert feed["native"]["engines"]==pace.radar.ENGINES
    result["inputs"].extend([old.old.VOTES,old.old.ACCOUNTS])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,pace.__file__,old.__file__,old.peer.__file__,
                             inside.__file__,chain.__file__,c.__file__,pace.payoff.q.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            book,prior,market,grid = start(name)
            items = [t for t in book["tickets"] if not t["draw"]]
            evidence,count = review(name,items,feed,ref["periods"][name]["evidence"],market,grid,exe)
            keep = {k for k,v in evidence.items() if v["keep"]}
            record = pace.payoff.q.audit(name,book,prior,market,grid,keep)
            removed = Counter(t["model"] for t in items if t["event"] not in keep)
            result["periods"][name] = dict(record,evidence=evidence,removed=dict(removed),verified=count,
                   unavailable=sum(v["clock"] is None for v in evidence.values()))
            print(name,removed,count,flush=True)
    a,b = [result["periods"][name]["evidence"] for name in ("primary","recent")]
    common = {k for k in a.keys()&b.keys() if a[k]["signal"]==b[k]["signal"]}
    assert common and all(a[k]==b[k] for k in common)
    result["common"] = len(common)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

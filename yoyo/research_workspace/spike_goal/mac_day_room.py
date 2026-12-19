"""Use a full day of six-month goal growth as the minimum nominal reward.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_day_room <directory>
This is a hypothesis about room, not a forecast of fills. Anchor the days to
the signal calendar so overlapping windows never change a decision.
"""
from calendar import monthrange
from datetime import datetime, timezone
import math
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_goal_pace as pace
from . import mac_opposing_stop as stopped
from . import mac_peer_first_exit as peer
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import observe as o
from . import peers as p
from . import radar

RULE = Path(__file__).with_name("radar")/"MacDayRoom.swift"
FIVE = "663aebc18cdd6401ad977c1bd2a3e4e12619de877ae7741d9764224cd7109ed7"
HOUR = "c8b72e42c28616896950a9261bbe641aa5299a24a8b9a2164b6db8cd5458d4a4"
FOUR = "4b96c455cd3e44186e722dd421671d1957a54acf419fa8a2775fd31d167f038b"


def feeds(result):
    """Recover all later chart sources beyond the earlier M30 reference."""
    groups,picks = pace.feeds(result)
    h = m.slow.hour
    def load(folder,slug,digest):
        result["inputs"].append(digest)
        return p.archive(folder/("okx26-"+slug+".json.gz"),digest)
    h4 = h.four.signal
    f = m.five.signal
    four = load(h.H4.parent,"mac-four-structures",FOUR)
    later = load(h4.LATE,"four-retest",h4.history.fc.FEED)
    hour = load(m.slow.INPUT.parent,"mac-hour-pool",HOUR)
    _,middle,recent = h.signal.inputs()
    result["inputs"].extend(h.signal.INPUTS)
    five = load(m.M5.parent,"mac-five-pool",FIVE)
    last = load(f.LATE,"structure-five",f.FEED)
    assert four["native"]==later["native"] and five["native"]==last["native"]
    assert hour["native"]==middle["sources"]==recent["sources"]
    assert all(d["native"]["engines"]==radar.ENGINES for d in (four,hour,five))
    groups.extend([(h.four.PREFIX,None,four["batches"]+later["batches"]),
                   (h.PREFIX,None,hour["batches"]+middle["batches"]+recent["batches"]),
                   (m.five.PREFIX,None,five["batches"]+last["batches"])])
    return groups,picks


def days(at):
    """Six UTC calendar months from the observation, clipping missing end-of-month dates."""
    start = datetime.fromtimestamp(at/1000,timezone.utc).date()
    offset,month0 = divmod(start.month+5,12)
    year,month = start.year+offset,month0+1
    end = start.replace(year=year,month=month,day=min(start.day,monthrange(year,month)[1]))
    return (end-start).days


def query(r):
    """Only native close and plan fields at the original decision timestamp."""
    return dict(side=r["side"],model=r["model"],close=r["close"],mid=r["mid"],stop=r["stop"],
                target=r["target"],days=days(r["t"]),risk=c.RISK,cap=c.CAP,
                marketCost=c.TAKER+c.SLIP,limitCost=c.MAKER)


def project(q):
    levels = radar.levels(q,q["close"],0.)
    assert levels and 181<=q["days"]<=184
    price = q["close"]
    units = min(q["risk"]/abs(price-q["stop"]),q["cap"]/price)
    legs = [(q["side"]*(v-price)-q["limitCost"]*v-q["marketCost"]*price)*units for v in levels[1:]]
    gain = sum(legs)/2
    needed = math.pow(100.,1./q["days"])-1.
    return dict(gain=gain,needed=needed,keep=gain>=needed)


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let inputs = try JSONDecoder().decode([MacDayRoom].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(inputs.map { $0.eligible }))
""")
    exe = folder/"room"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def evaluate(name,inputs,sources,exe):
    book,ref,market,grid = inputs
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    rows = pace.rows(name,sources,actual.keys())
    asks = {k:query(r) for k,r in rows.items()}
    proof = {k:dict(project(q),signal=rows[k]["t"]) for k,q in asks.items()}
    assert pace.native.invoke(exe,list(asks.values()))==[v["keep"] for v in proof.values()]
    cut = int(grid[len(grid)//2])
    early = [k for k,v in proof.items() if v["signal"]<=cut]
    assert pace.native.invoke(exe,[asks[k] for k in early])==[proof[k]["keep"] for k in early]
    pace.reconcile(name,actual,rows,grid,market)
    rec = peer.audit(name,book,ref,market,grid,proof)
    stopped.classify(book,ref,rec)
    return dict(rec,clipped=len(early))


def load():
    result,start,_ = m.restore(pool.LEDGER)
    result.update(windows=chain.WINDOWS)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,pace.__file__,pace.native.__file__,
        pool.__file__,m.__file__,m.five.stats.__file__,m.slow.hour.signal.__file__,peer.q.__file__,peer.__file__,
        stopped.__file__,stopped.blocks.__file__,chain.__file__,c.__file__,radar.__file__])})
    return result,start,feeds(result)


def main(root):
    out = root/"okx26-mac-day-room.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,sources = load()
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),sources,exe)
    result["shared"] = peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Listen to the latest first-leg settlements of the same model on other coins.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_peer_first_exit <directory>
Real and matched orders inherit the same membership. Independent native plans
emit a receipt only on their completed close, regardless of available slots.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_quality as q
from . import mac_relative_day as pool
from . import mac_strong_m4 as m
from . import observe as o

RULE = Path(__file__).with_name("radar")/"MacPeerFirstExit.swift"


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let inputs = try JSONDecoder().decode([MacPeerFirstExit].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(MacPeerFirstExit.replay(inputs)))
""")
    exe = tmp/"vote"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def invoke(exe,events):
    payload = json.dumps(events,allow_nan=False).encode()
    answers = json.loads(subprocess.check_output([exe],input=payload))
    assert len(answers)==sum("paid" not in r for r in events) and all(type(x) is bool for x in answers)
    return answers


def messages(items,grid):
    """Only publish the first leg after its final five-minute candle closes."""
    out = []
    for t in items:
        if t["draw"]:
            continue
        signal = t["time"]-o.FIVE
        assert grid[t["i"]-1]==signal and t["side"] in (-1,1)
        week = m.pace.week_window(signal)
        body = {k:t[k] for k in ("symbol","side","model","event")}
        body["week"] = week["start"]
        out.append(dict(body,time=signal))
        first, = [x for x in t["legs"] if x["key"].endswith("/0")]
        when = int(grid[first["j"]])
        assert t["time"]<when and t["time"]<=first["exit_time"]<=when
        paid = first["reason"]==4
        if paid:
            assert abs(first["exit_price"]-t["targets"][0])<1.e-8
        if when<week["expires"]:
            out.append(dict(body,time=when,quote=t["time"],score=t["score"],paid=paid))
    return sorted(out,key=lambda e:(e["time"],"paid" not in e,e["event"]))


def listen(events):
    """Read the last close with at least one other coin, keeping one vote per coin."""
    batches,proof = defaultdict(list),{}
    for e in events:
        group = batches[e["week"],e["model"],e["side"]]
        if "paid" in e:
            if not group or group[-1][0]!=e["time"]:
                group.append((e["time"],[]))
            group[-1][1].append(e)
            continue
        signal = e["time"]
        chosen,clock = {},None
        for at,batch in reversed(group):
            assert at<=signal
            for r in sorted(batch,key=lambda v:(-v["quote"],-v["score"],v["event"])):
                if r["symbol"]!=e["symbol"]:
                    chosen.setdefault(r["symbol"],r)
            if chosen:
                clock = at
                break
        votes = {v["event"]:v["paid"] for v in chosen.values()}
        proof[e["event"]] = dict(signal=signal,clock=clock,votes=votes,keep=sum(votes.values())*2>len(votes))
    return proof


def verify(book,grid,exe):
    raw = messages(book["tickets"],grid)
    proof = listen(raw)
    assert invoke(exe,raw)==[v["keep"] for v in proof.values()]
    cut = int(grid[len(grid)//2])
    prefix = [e for e in raw if e["time"]<=cut]
    part = listen(prefix)
    assert part=={k:v for k,v in proof.items() if v["signal"]<=cut}
    assert invoke(exe,prefix)==[v["keep"] for v in part.values()]
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    other = listen(messages([alt.get(chain.cap.key(t),t) for t in book["tickets"]],grid))
    assert proof.keys()==other.keys()
    changed = sorted(k for k,v in proof.items() if v["keep"]!=other[k]["keep"])
    return proof,len(part),changed


def audit(name,book,ref,market,grid,proof):
    keep = {k for k,v in proof.items() if v["keep"]}
    rec = q.audit(name,book,ref,market,grid,keep)
    selected = m.five.stats.cell(book["tickets"],keep)
    counts = Counter(t["model"] for t in book["tickets"] if not t["draw"] and t["event"] in keep)
    assert sum(counts.values())==len(keep)
    return dict(rec,selected=selected,models=dict(counts),proof=proof)


def overlap(periods):
    a,b = [periods[k]["proof"] for k in ("primary","recent")]
    first = m.pace.week_window(chain.WINDOWS["recent"][0])["expires"]
    keys = [k for k in a.keys()&b.keys() if a[k]["signal"]==b[k]["signal"]>=first]
    assert keys and all(a[k]==b[k] for k in keys)
    return len(keys)


def main(root):
    out = root/"okx26-mac-peer-first-exit.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = m.restore(pool.LEDGER)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,m.__file__,pool.__file__,
                      m.five.stats.__file__,q.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            book,ref,market,grid = start(name)
            proof,clipped,changed = verify(book,grid,exe)
            rec = audit(name,book,ref,market,grid,proof)
            if changed:
                keys = {k for k,v in proof.items() if v["keep"]}^set(changed)
                sub = q.pc.subset(book,keys)
                alternatives = {chain.cap.key(t):t for t in book["alternative"]}
                rec["alternate"] = {k:c.allocate([alternatives.get(chain.cap.key(t),t) for t in group],market,grid)
                                   for k,group in chain.cc.groups(sub["tickets"])}
            result["periods"][name] = dict(rec,clipped=clipped,changed=changed)
    result["shared"] = overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Replay the Swift reference-coin observer across a fixed expiry date.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_coin_clock <directory>
Keep baseline ranking accounts independent and flat at their fixed half
ends. Only new signals see an update. Neither funded nor simulated seats
are reset at a ranking boundary in the rolling account.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_watch_coin as prior
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-watch-coin-okx26-20261219-v1"/"okx26-mac-watch-coin.json.gz"
SHA = "b839aae2f8e2a8a41a67e18f433edfd578fe6d0b5bcf4239781f8ed5b429c827"
RULE = Path(__file__).with_name("radar")/"MacPriorCoin.swift"
source,policy = prior.source,prior.policy


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let events = try JSONDecoder().decode([MacPriorCoin.Message].self, from: data)
var observer = MacPriorCoin()
let decisions = events.compactMap { observer.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(decisions))
""")
    exe = folder/"coin-clock"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def select(signals,closed,exe):
    """Only fully settled summaries strictly before the decision can contribute."""
    keys = sorted(signals,key=lambda k:(signals[k]["signal"],k))
    events = [dict(time=signals[k]["signal"],symbol=signals[k]["symbol"]) for k in keys]
    last = events[-1]["time"]
    events.extend(dict(time=end,settled=values) for k,(end,values) in closed.items()
                  if k!="recent" and end<last)
    events.sort(key=lambda r:(r["time"],"settled" in r))
    def run(rows):
        return json.loads(subprocess.check_output([exe],input=json.dumps(rows,allow_nan=False).encode()))
    votes = run(events)
    assert len(votes)==len(keys)
    for i,event in enumerate(events):
        if "settled" in event:
            assert run(events[:i])==votes[:sum("symbol" in q for q in events[:i])]
    result = {}
    for k,v in zip(keys,votes):
        t,s = signals[k]["signal"],signals[k]["symbol"]
        choice = prior.pick(t-1,closed)
        coin = choice["symbol"] if choice else None
        assert v.get("excluded")==coin and v.get("cutoff")== (choice and choice["closed"])
        assert v["allowed"]==(coin!=s)
        result[k] = dict(v,symbol=s,signal=t)
    return result


def replay(book,market,grid,ref,old,proof,seat,cut):
    eligible = policy.shadow.labels(book,ref["proof"])
    assert proof.keys()==ref["proof"].keys()
    coin = old["choice"]["symbol"]
    frozen = {k for k,v in proof.items() if v["symbol"]!=coin}
    latest = {k for k,v in proof.items() if v["allowed"]}
    assert all(proof[k]["signal"]>cut for k in frozen^latest)
    def run(keys):
        selected = source.pc.subset(book,keys)
        alt = {chain.cap.key(t):t for t in selected["alternative"]}
        groups = dict(chain.cc.groups(selected["tickets"]))
        prior.early.paired(groups)
        return {k:prior.reserve(ts,eligible&keys,alt,market,grid,seat) for k,ts in groups.items()}
    before,after = run(frozen),run(latest)
    rows = {}
    for k,a in after.items():
        b = before[k]
        assert all(old["chronological"][k][i]==v for i,v in prior.summary(b).items())
        rows[k] = dict(prior.summary(a),previous=b["end"],impact=chain.effect(b,a,latest-frozen),
                       accepted=a["accepted"],virtual=a["virtual"])
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    def already(v):
        return {j["event"]:j for j in v["accepted"] if actual[j["event"]]["time"]<=cut}
    def active(v):
        ids = set(v["virtual"])|{j["event"] for j in v["accepted"]}
        return sorted(k for k in ids if actual[k]["time"]<=cut<grid[actual[k]["last"]])
    left,right = before["all"],after["all"]
    assert already(left)==already(right) and active(left)==active(right)
    return dict(accounts=rows,restored=sorted(latest-frozen),blocked=sorted(frozen-latest),
                carried=active(right),paid_before=len(already(right)),proof=proof)


def main(root):
    out = root/"okx26-mac-coin-clock.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    assert old["sources"][Path(prior.__file__).name]==o.sha(Path(prior.__file__))
    result,start = policy.weeks.watch.prior.baseline()
    ref = p.archive(source.desk.history.SOURCE,source.desk.history.SHA)["periods"]
    first = prior.early
    ref.update(p.archive(first.PREVIOUS,first.VERIFIED)["periods"])
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    assert all(old[k]==result[k]==daily[k] for k in ("versions","risk","costs"))
    closed = {}
    for name,(begin,end) in source.WINDOWS.items():
        if name=="recent":
            continue
        net = prior.contributions(ref[name])
        assert net==old["periods"][name]["contributions"]
        assert all(begin<=r["signal"]<end for r in ref[name]["proof"].values())
        closed[name] = end,net
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        seat = policy.shadow.seat.build(Path(tmp))
        fixed = {}
        for name in closed:
            row = old["periods"][name]
            votes = select(ref[name]["proof"],closed,exe)
            coin = row["choice"] and row["choice"]["symbol"]
            assert all(v.get("excluded")==coin for v in votes.values())
            fixed[name] = dict(checked=len(votes),excluded=coin)
        name = "recent"
        base,_,broad,market,grid = start(name)
        book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
        proof = select(ref[name]["proof"],closed,exe)
        rolling = replay(book,market,grid,ref[name],old["periods"][name],proof,seat,closed["primary"][0])
    result.update(windows=source.WINDOWS,fixed=fixed,periods={name:rolling},
                  swift=subprocess.check_output(["swiftc","--version"],text=True))
    result["inputs"] = old["inputs"]+[SHA]
    result["sources"] = dict(old["sources"])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE])})
    print(fixed,len(rolling["restored"]),len(rolling["blocked"]),len(rolling["carried"]),
          [a["end"] for a in rolling["accounts"].values()])
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

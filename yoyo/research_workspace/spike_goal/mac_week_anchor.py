"""Bound and replay the Mac union of V4.2 and subsequent weekly V3 plans.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_week_anchor <directory>
A V4.2 quote can remain informative after its exit. No future leg, closing
date or funding status is used for eligibility. No oracle IDs are exported.
"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_clock_spares as capacity
from . import mac_day_room as day
from . import mac_v4_before_v3 as live
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacWeekAnchor.swift"
family = live.both.versions.family


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacWeekAnchor.Message].self, from: data)
var watcher = MacWeekAnchor()
let votes = rows.compactMap { watcher.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(votes))
""")
    exe = folder/"weekly"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(exe)],check=True)
    return exe


def messages(items,grid):
    """Calendar membership uses confirmation close, not the later execution receipt."""
    events = []
    for t in items:
        at = int(grid[t["i"]-1])
        assert at==t["time"]-o.FIVE and t["side"] in (-1,1) and not t["draw"]
        week = day.pace.week_window(at)["week"]
        group = f'{week}/{t["symbol"]}/{t["side"]}'
        quote = family(t["event"])=="V4.2"
        events.append(dict(time=t["time"] if quote else at,key=group,event=t["event"],
                           score=t["score"],publish=quote))
    return sorted(events,key=lambda r:(r["time"],r["publish"],-r["score"],r["event"]))


def verify(events,exe):
    """Check every stream answer with an independent strict as-of search."""
    def run(rows):
        return json.loads(subprocess.check_output([exe],input=json.dumps(rows).encode()))
    quotes = defaultdict(list)
    for row in events:
        if row["publish"]:
            quotes[row["key"]].append(row)
    keys,expected = [],[]
    for q in events:
        if not q["publish"]:
            seen = [v for v in quotes[q["key"]] if v["time"]<q["time"]]
            source = min(seen,key=lambda r:(-r["time"],-r["score"],r["event"])) if seen else None
            keys.append(q["event"])
            expected.append(source["event"] if source else "")
    assert run(events)==expected
    prefix = events[:len(events)//2]
    assert run(prefix)==expected[:sum(not v["publish"] for v in prefix)]
    return dict(zip(keys,expected))


def label(events,parents):
    first,proof = {},{}
    for r in events:
        k,t = r["event"],r["time"]
        if r["publish"]:
            role,anchor,at = "original",None,t-o.FIVE
        else:
            anchor,at = parents[k],t
            role = "none" if not anchor else "first" if first.setdefault(anchor,t)==t else "repeat"
        assert k not in proof
        proof[k] = dict(signal=at,role=role,source=anchor,keep=role!="none")
    return proof


def describe(items,account,proof):
    """Attribute only actual allocations. Count blocking observations, not hypothetical profits."""
    paid = {t["event"]:t["net"] for t in account["accepted"]}
    skipped = dict(account["skips"])
    held,blocked = {},Counter()
    summary = {}
    for r in ("original","first","repeat"):
        ids = [t["event"] for t in items if proof[t["event"]]["role"]==r]
        net = [paid[k] for k in ids if k in paid]
        summary[r] = dict(plans=len(ids),trades=len(net),wins=sum(x>0 for x in net),net=sum(net))
    assert sum(v["trades"] for v in summary.values())==account["trades"]
    assert abs(sum(v["net"] for v in summary.values())-account["components"]["net"])<1.e-6
    eth = {}
    for t in sorted(items,key=capacity.exact.limit.order):
        k,s = t["event"],t["symbol"]
        held = {coin:v for coin,v in held.items() if v["last"]>t["i"]}
        active = [v["event"] for v in held.values()]
        reason = "busy" if s in held else "capacity" if len(held)==c.SLOTS else "paid"
        assert (k in paid)==(reason=="paid") and skipped.get(k,"paid")==reason
        if k in paid:
            held[s] = t
        else:
            binding = [held[s]["event"]] if s in held else active
            if any(proof[v]["role"]=="repeat" for v in binding):
                blocked[proof[k]["role"]+"/"+reason] += 1
        if "/ETH-USDT-SWAP/2026-12-14/M2-A/" in k and 1797436800000<=proof[k]["signal"]<1797523200000:
            eth[k] = dict(proof[k],at=t["time"],status=reason,net=paid.get(k),occupied=active)
    return dict(roles=summary,repeat_in_conflicts=dict(blocked),eth=eth)


def ceiling(items,market,grid,actual):
    chosen,high = capacity.envelope(items,set(),set(),market,grid,actual)
    account = c.allocate(chosen,market,grid,sample_at=slice(None))
    assert not account["skips"] and len(chosen)==account["trades"]
    capacity.exact.cost.check(high["terminal"],account["end"])
    if actual:
        assert account["sampled_equity"].max()<=high["peak_upper"]+1.e-5
    return dict(terminal=high["terminal"],peak_upper=high.get("peak_upper"),
                trades=account["trades"],wins=account["win"])


def evaluate(name,inputs,old,exe):
    book,ref,market,grid = inputs
    items = [t for t in book["tickets"] if not t["draw"]]
    events = messages(items,grid)
    proof = label(events,verify(events,exe))
    prior = live.forward(items,old["decisions"],grid)
    assert proof.keys()==old["decisions"].keys()
    in_week = {k for k,v in prior.items() if day.pace.week_window(v["signal"])["week"]==
               day.pace.week_window(old["decisions"][v["source"]]["signal"])["week"]}
    assert all(proof[k]["keep"] for k in in_week)
    keep = {k for k,v in proof.items() if v["keep"]}
    groups = dict(chain.cc.groups([t for t in book["tickets"] if t["event"] in keep]))
    capacity.source.early.paired(groups)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    assert messages(chain.cap.downside(items,alt),grid)==events
    results = {}
    for k,rows in groups.items():
        current = chain.fv.value(rows,alt,market,grid)
        stats = capacity.source.early.summary(current)
        upper = ceiling(rows,market,grid,k in ("all","matched"))
        assert current["end"]<=upper["terminal"]+1.e-5
        if upper["peak_upper"] is not None:
            assert current["highest"]<=upper["peak_upper"]+1.e-5
        detail = describe(rows,current,proof)
        if k!="all":
            detail.pop("eth")
        results[k] = dict(stats,**detail,baseline=ref[k]["end"],hindsight_only=upper)
    return dict(accounts=results,proof=proof,covered_live=len(in_week),outside_week=len(prior)-len(in_week))


def main(root):
    out = root/"okx26-mac-week-anchor.json.gz"
    if out.exists():
        raise FileExistsError(out)
    archive = p.archive(live.SOURCE,live.SHA)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    assert all(archive[k]==result[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in archive["windows"].items()}==chain.WINDOWS
    assert archive["sources"]["mac_version_follow.py"]==o.sha(Path(live.both.__file__))
    result.update(windows=chain.WINDOWS,swift=subprocess.check_output(["swiftc","--version"],text=True))
    result["inputs"].append(live.SHA)
    files = [__file__,RULE,live.__file__,live.both.__file__,live.both.versions.__file__,capacity.__file__,
             capacity.extra.__file__,capacity.exact.__file__,capacity.exact.limit.__file__,
             capacity.exact.limit.hull.__file__,capacity.exact.limit.rank.__file__,capacity.exact.cost.__file__,
             capacity.source.early.__file__,day.__file__,day.pace.__file__,day.peer.__file__,
             sys.modules[day.pace.week_window.__module__].__file__,chain.__file__,chain.mk.__file__,
             chain.mk.oc.__file__,chain.fv.__file__,chain.cap.__file__,chain.cc.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            data = evaluate(name,start(name),archive["periods"][name],exe)
            result["periods"][name] = data
            a = data["accounts"]["all"]
            print(name,a["candidates"],a["trades"],round(a["end"],2),round(a["max_dd"]*100,2),
                  round(a["hindsight_only"]["terminal"],2),round(a["hindsight_only"]["peak_upper"],2),flush=True)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

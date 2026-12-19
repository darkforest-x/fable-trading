"""Require a still-open structural plan before a weekly Mac decision.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_live_structure <directory>
Read transitions only when observed, regardless of actual account capacity.
All repeated V3 and V4.2 labels on identical terms are part of one parent.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_goal_pace as pace
from . import mac_peer_marks as marks
from . import mac_quality as q
from . import mac_slow_charts as slow
from . import observe as o
from . import peers as p

RULE = Path(__file__).with_name("radar")/"MacLiveStructure.swift"


def build(tmp):
    bridge = tmp/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacLiveStructure.Update].self, from: data)
var observer = MacLiveStructure()
let values = rows.compactMap { observer.consume($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(values))
""")
    binary = tmp/"observe"
    subprocess.run(["swiftc","-O",str(RULE),str(bridge),"-o",str(binary)],check=True)
    return binary


def arm(event):
    parts = event.split("/")
    if parts[0] in ("H1","H2","H4Struct","Mac15","M30","Weekly"):
        parts = parts[1:]
    assert parts[0] in ("V3","V4.2","V4.2-both")
    return parts[0]


def identity(keys,parts):
    """Names of simultaneous plans are available at their common quote.

    The V3 decision is timestamped before the quote. Resolve the prior
    structural membership only on observation, never from a later order.
    """
    families = {k:{arm(k)} for k in keys}
    for prefix,part in parts:
        copies = part["copies"]
        aliases = part.get("weekly_aliases",part.get("aliases",{}))
        assert copies.keys().isdisjoint(aliases) and set(copies.values())<=keys
        for child in aliases.keys()|copies.keys():
            parent = aliases.get(child,child)
            assert parent not in aliases
            saved = copies.get(parent,prefix+parent)
            families[saved].add(arm(child))
    return {k:sorted(v) for k,v in families.items()}


def origins(result):
    paths = [(chain.PREFIX,q.union.access.INPUT,q.union.access.DIGEST),
             (q.union.PREFIX,q.BASE,q.DIGEST),("",slow.hour.half.summer.SOURCE,slow.hour.half.POOL),
             ("",pace.diag.SOURCE,pace.SOURCE),("",slow.hour.H4,slow.hour.LEDGER),("",slow.INPUT,slow.DIGEST)]
    groups = {name:[] for name in chain.WINDOWS}
    for prefix,path,digest in paths:
        assert digest in result["inputs"]
        doc = p.archive(path,digest)
        for name,part in doc["periods"].items():
            groups[name].append((prefix,{k:part[k] for k in ("copies","aliases","weekly_aliases") if k in part}))
    return groups


def updates(items,labels,grid):
    """No eventual PnL, exit clock or target values in an earlier message."""
    rows = []
    for t in items:
        k,i = t["event"],t["i"]
        assert not t["draw"] and grid[i]==t["time"]==grid[i-1]+o.FIVE
        assert i<t["last"]==max(u["j"] for u in t["legs"])
        assert all(t["time"]<=u["exit_time"]<=grid[u["j"]] for u in t["legs"])
        data = dict(event=k,symbol=t["symbol"],side=t["side"])
        if "V3" in labels[k]:
            rows.append(dict(data,time=int(grid[i-1]),kind=1))
        if any(x!="V3" for x in labels[k]):
            rows.append(dict(data,time=int(grid[i]),kind=2))
            rows.append(dict(data,time=int(grid[t["last"]]),kind=0))
    return sorted(rows,key=lambda r:(r["time"],r["kind"],r["event"]))


def route(rows,exe):
    active,proof = {},{}
    for r in rows:
        group = active.setdefault((r["symbol"],r["side"]),{})
        t,k = r["time"],r["event"]
        if r["kind"]==0:
            assert group.pop(k)<t
        elif r["kind"]==2:
            assert k not in group
            group[k] = t
        else:
            assert r["kind"]==1 and k not in proof and k not in group
            assert all(v<t for v in group.values())
            proof[k] = dict(time=t,parents=sorted(group))
    swift = json.loads(subprocess.check_output([exe],input=json.dumps(rows).encode()))
    assert swift==[bool(v["parents"]) for v in proof.values()]
    return proof


def main(root):
    out = root/"okx26-mac-live-structure.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = slow.load()
    parts = origins(result)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,marks.__file__,
                      slow.__file__,q.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exe = build(Path(tmp))
        for name in chain.WINDOWS:
            book,ref,market,grid,_ = opening(name)
            items = [t for t in book["tickets"] if not t["draw"]]
            labels = identity({t["event"] for t in items},parts[name])
            rows = updates(items,labels,grid)
            proof = route(rows,exe)
            cut = grid[len(grid)//2]
            clipped = route([r for r in rows if r["time"]<=cut],exe)
            assert clipped=={k:v for k,v in proof.items() if v["time"]<=cut}
            accepted = {k for k,v in proof.items() if v["parents"]}
            rec = q.audit(name,book,ref,market,grid,accepted)
            counts = Counter("+".join(v) for v in labels.values())
            result["periods"][name] = dict(rec,proof=proof,clipped=len(clipped),families=dict(counts))
            print(name,len(proof),len(accepted),len(clipped),counts,flush=True)
    a,b = [result["periods"][k]["proof"] for k in ("primary","recent")]
    start = pace.week_window(chain.WINDOWS["recent"][0])["expires"]
    common = {k for k in a.keys()&b.keys() if start<=a[k]["time"]==b[k]["time"]}
    assert common and all(a[k]==b[k] for k in common)
    result["shared"] = len(common)
    print("shared",len(common),"ETH",b[marks.ETH])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

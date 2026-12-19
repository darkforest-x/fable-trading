"""Test cross-family confirmation on the same six-clock Mac proposals.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_cross_family <directory>
All M1 subtypes share one family. A current query sees the latest live quote
from another family before learning its direction. No later quote or paid flag.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import mac_middle_month as mid
from . import mac_same_coin as same
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-same-coin-okx26-20261219-v1"/"okx26-mac-same-coin.json.gz"
SHA = "efee90cfeda24aec585e8849d99fa3e8021d90e0d3258edc312f35b5f57f15c8"
RULE = Path(__file__).with_name("radar")/"MacCrossFamily.swift"


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacCrossFamily.Message].self, from: data)
var observer = MacCrossFamily()
let output = rows.compactMap { observer.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(output))
""")
    exe = folder/"family"
    subprocess.run(["swiftc","-O",str(same.votes.RULE),str(same.RULE),str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def replay(rows,models,exe):
    """Python removes the current family directly from the per-symbol quote set."""
    live,proof = {},{}
    messages = []
    for r in rows:
        k,s = r["event"],r["symbol"]
        model = models[k]
        messages.append(dict(model=model,row=r))
        if r["kind"]==0:
            assert live.pop(k)["symbol"]==s
        elif r["kind"]==2:
            assert k not in live
            live[k] = r
        else:
            assert r["kind"]==1 and k not in proof
            candidates = [v for j,v in live.items() if v["symbol"]==s and models[j][:2]!=model[:2]]
            v = min(candidates,key=lambda a:(-a["time"],-a["score"],a["event"]),default=None)
            assert v is None or v["time"]<r["time"]
            proof[k] = dict(signal=r["time"],side=r["side"],source=v["event"] if v else "",
                            keep=v is not None and v["side"]==r["side"])
    expected = [[v["source"],str(int(v["keep"]))] for v in proof.values()]
    assert json.loads(subprocess.check_output([exe],input=json.dumps(messages).encode()))==expected
    return proof


def evaluate(name,inputs,old,exe):
    book,ref,market,grid = inputs
    items = [t for t in book["tickets"] if not t["draw"]]
    models = {t["event"]:t["model"] for t in items}
    assert set(models.values())<={"M1-A","M1-B","M1-C","M1-D","M2-A","M4-A"}
    events = same.votes.messages(items,grid)
    proof = replay(events,models,exe)
    cut = grid[len(grid)//2]
    partial = replay([v for v in events if v["time"]<=cut],models,exe)
    assert partial=={k:v for k,v in proof.items() if v["signal"]<=cut}
    assert proof.keys()==old["proof"].keys()==models.keys()
    for k,v in old["proof"].items():
        if not v["source"] or models[k][:2]!=models[v["source"]][:2]:
            assert proof[k]==v
    before,after = [{k for k,v in group.items() if v["keep"]} for group in (old["proof"],proof)]
    pc = day.peer.q.pc
    chain.check_book(pc.subset(book,before),old["accounts"],market,grid)
    result = day.peer.audit(name,book,ref,market,grid,proof)
    day.stopped.classify(book,ref,result)
    combo = {k for k in after if models[k]=="M2-A" and models[proof[k]["source"]]=="M1-C"}
    for label,account in result["accounts"].items():
        account["vs_same"] = chain.effect(old["accounts"][label],account,after-before)
        pairs = [r for r in account["accepted"] if r["event"] in combo]
        account["c_to_a"] = dict(n=len(pairs),win=sum(t["net"]>0 for t in pairs),net=sum(t["net"] for t in pairs))
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    other = [alt.get(chain.cap.key(t),t) for t in book["tickets"]]
    adverse = replay(same.votes.messages([t for t in other if not t["draw"]],grid),models,exe)
    assert adverse.keys()==proof.keys()
    changed = sorted(k for k in proof if proof[k]["keep"]!=adverse[k]["keep"])
    if changed:
        subset = [t for t in other if adverse[t["event"]]["keep"]]
        result["alternate"] = {k:c.allocate(g,market,grid) for k,g in chain.cc.groups(subset)}
    if name=="recent":
        k = mid.ETH
        actual = result["accounts"]["all"]
        row = next((r for r in actual["accepted"] if r["event"]==k),None)
        status = "paid" if row else dict(actual["skips"])[k] if k in after else "filtered"
        result["eth"] = dict(proof[k],status=status,net=row["net"] if row else None)
    pairs = Counter(models[proof[k]["source"]]+"/"+models[k] for k in sorted(after))
    return dict(result,pairs=dict(pairs),clipped=len(partial),changed=changed,
                retained=len(before&after),removed=len(before-after),added=len(after-before))


def main(root):
    out = root/"okx26-mac-cross-family.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    previous = p.archive(SOURCE,SHA)
    assert previous["sources"]["mac_same_coin.py"]==o.sha(Path(same.__file__))
    assert all(result[k]==previous[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in previous["windows"].items()}==chain.WINDOWS
    result.update(windows=chain.WINDOWS,swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    result["inputs"].append(SHA)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,RULE,same.__file__,same.RULE,mid.__file__,
        same.votes.__file__,same.votes.RULE,same.votes.prior.__file__,day.__file__,day.peer.__file__,
        day.peer.q.__file__,day.stopped.__file__,day.stopped.blocks.__file__,day.m.five.stats.__file__,
        day.peer.q.pc.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name in chain.WINDOWS:
            result["periods"][name] = evaluate(name,start(name),previous["periods"][name],exe)
    result["shared"] = day.peer.overlap(result["periods"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

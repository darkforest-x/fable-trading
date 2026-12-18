"""Compare last-test with extreme-wick anchoring on original 15m structure packets.

.venv/bin/python -m yoyo.research_workspace.spike_goal.local_wick <directory>
Observe both range histories on the same prefix. Only the alternate engine
needs a new model replay. Original last-test observations remain immutable.
"""
from collections import Counter
from pathlib import Path
import sys

from . import capital as c
from . import depth
from . import local_five as local
from . import local_lower as ll
from . import local_quarter as q
from . import observe as o
from . import peers as p
from . import reclaim as x
from . import structure_five_capital as sc


def source(period):
    assert period=="m15"
    body = local.source(period)
    assert body.count("useLastTest: true")==2
    body = body.replace("useLastTest: true","useLastTest: lastTest")
    for old,new in (
        ("let mode: StructureConfirmationMode","let mode: StructureConfirmationMode\n    let lastTest: Bool"),
        ("_ mode: StructureConfirmationMode) {","_ mode: StructureConfirmationMode, _ lastTest: Bool = false) {"),
        ("self.mode = mode","self.mode = mode\n        self.lastTest = lastTest"),
        ("var checks = 0","""var checks = 0
var counts = [String:Int]()
func compareBoxes(_ k: String, _ old: [StructureRange], _ fresh: [StructureRange], _ at: Double) {
    let before = old.last.flatMap { $0.isActive(at:at) ? $0 : nil }
    let after = fresh.last.flatMap { $0.isActive(at:at) ? $0 : nil }
    if before != nil { counts[k+"/old", default:0] += 1 }
    if after != nil { counts[k+"/new", default:0] += 1 }
    if before != after { counts[k+"/different", default:0] += 1 }
    if let b = before, let a = after, a.low != b.low || a.high != b.high {
        counts[k+"/repriced", default:0] += 1
    }
}"""),
        ("    let warmup =","""    var onePrior = RangeChanges(a.q,.singleSide,true)
    var twoPrior = RangeChanges(a.q,.bothSides,true)
    let warmup ="""),
        ("        _ = single.advance([],at,false)","""        _ = onePrior.advance([],at,false)
        _ = twoPrior.advance([],at,false)
        _ = single.advance([],at,false)"""),
        ("        if check { checks += 2 }","""        let prevOne = onePrior.advance(bars,at,check)
        let prevTwo = twoPrior.advance(bars,at,check)
        compareBoxes("V4.2",prevOne,one,at)
        compareBoxes("V4.2-both",prevTwo,two,at)
        if check { checks += 2 }"""),
        ('["rows":observer.rows,','["range_counts":counts,"rows":observer.rows,'),
    ):
        assert body.count(old)==1,old
        body = body.replace(old,new)
    return body


def compare(before,after):
    """Retain event identity and clock. No retrospective credit for moved pivots."""
    def lookup(rows):
        return {r["event"]:r for r in sc.available(rows)}
    a,b = lookup(before),lookup(after)
    keys = a.keys()&b.keys()
    return dict(common=len(keys),changed=sorted(k for k in keys if a[k]!=b[k]),
                removed=sorted(a.keys()-b.keys()),added=sorted(b.keys()-a.keys()))


def main(root):
    out = root/"okx26-local-wick.json.gz"
    if out.exists():
        raise FileExistsError(out)
    slug,digest,_ = ll.LOCAL["15m"]
    path = p.ROOT/f"exp-spike-local-{slug}-okx26-20261219-v1"/f"okx26-local-{slug}.json.gz"
    old = p.archive(path,digest)
    assert old["period"]=="m15"
    data = local.extract(old,digest,"m15",q.scan,*o.load_adapter(),source_factory=source)
    data.update(generator=o.sha(Path(__file__)),driver=o.sha(Path(local.__file__)),differences={})
    unique = {b["feed_sha"]:b for b in data["batches"]}
    summary = Counter()
    for b in unique.values():
        summary.update(b["range_counts"])
    assert data["validation"]["decisions"]==old["validation"]["decisions"]
    data.update(range_counts=dict(summary))
    print("unique",summary,flush=True)
    for name in x.WINDOWS:
        left,right = [depth.index(d["batches"],name).values() for d in (old,data)]
        report = data["differences"][name] = {}
        for arm in sc.ARMS:
            diffs = compare([r for r in left if r["arm"]==arm],[r for r in right if r["arm"]==arm])
            report[arm] = diffs
            print(name,arm,{k:(len(v) if isinstance(v,list) else v) for k,v in diffs.items()},flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

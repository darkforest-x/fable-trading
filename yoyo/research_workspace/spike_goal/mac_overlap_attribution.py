"""Reconcile two overlapping Mac payer windows without creating orders.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_overlap_attribution <directory>
Use original marked positions even across the overlap cuts. Compare actual
decisions and normalized paths separately from matched-clock performance.
"""
from math import log, prod
from pathlib import Path
import sys
import tempfile

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_v4_before_v3 as previous
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-v4-before-v3-okx26-20261219-v1"/"okx26-mac-v4-before-v3.json.gz"
SHA = "e8efcac26d37146af0adc92221c4f8506ade32859c14fc235efb9f1c2495b3d2"
both,policy = previous.both,previous.policy
PRIMARY,RECENT = chain.WINDOWS["primary"],chain.WINDOWS["recent"]
LEFT,RIGHT = RECENT[0],PRIMARY[1]
FIRST = policy.weeks.cal.week_window(LEFT)["expires"]
LAST = policy.weeks.cal.week_window(RIGHT)["start"]


def segments(times,curve,cuts):
    """Mark inclusive close boundaries once without flatting a position at a cut."""
    j = np.searchsorted(times,cuts)
    assert tuple(times[j])==tuple(cuts) and all(np.diff(j)>0)
    marks = curve[j]
    assert marks[0]==c.CAPITAL and marks[-1]==curve[-1] and np.all(marks>0)
    growth = (marks[1:]/marks[:-1]).tolist()
    assert abs(c.CAPITAL*prod(growth)-curve[-1])<1.e-7
    return dict(times=cuts,equity=marks.tolist(),growth=growth)


def bridge(data):
    """Compare the supplement-to-baseline equity ratios across overlapping dates."""
    def relative(name):
        pair = data[name]
        a,b = pair["base"],pair["extra"]
        assert a["times"]==b["times"] and len(a["growth"])==len(b["growth"])==4
        return [x/y for x,y in zip(b["growth"],a["growth"])]
    old,new = relative("primary"),relative("recent")
    factors = [1/old[0],*[x/y for x,y in zip(new[:3],old[1:])],new[-1]]
    assert abs(prod(factors)*prod(old)-prod(new))<1.e-12
    return dict(primary=prod(old),recent=prod(new),factors=factors,
                log_points=[100*log(v) for v in factors])


def reconcile(old,new,left,right):
    """Compare signal times, including virtual orders and the side of the last settlement."""
    def keep(rows):
        return {k:v for k,v in rows.items() if left<=v["signal"]<right}
    a,b = keep(old),keep(new)
    common = a.keys() & b.keys()
    changes = {q:sorted(k for k in common if a[k][q]!=b[k][q])
               for q in ("signal","terms","funding","reserve","funded","expiry","last","net_r")}
    return dict(primary=len(a),recent=len(b),common=len(common),left_only=sorted(a.keys()-common),
                right_only=sorted(b.keys()-common),changes=changes,
                funded=sum(a[k]["funded"] and b[k]["funded"] for k in common))


def snapshot(items,grid,proof,held,funded):
    result = {}
    for t in items:
        k = t["event"]
        v = proof[k]
        assert k not in result and not t["draw"] and t["time"]==v["signal"]+o.FIVE
        result[k] = dict(signal=v["signal"],terms=[t[q] for q in ("symbol","side","model","score",
                         "price","stop","targets")],funding=[v["settlement"],v["rate"],v["keep"]],
                         reserve=k in held,funded=k in funded,expiry=int(grid[t["end_i"]]),
                         last=int(grid[t["last"]]),net_r=t["net_r"])
    return result


def replay(name,inputs,watch,paid,forward,full,exe):
    base,_,broad,market,grid = inputs
    core = policy.weeks.recover(base,broad,watch["added"])
    join = previous.ext.scope.scoped(previous.ext.join,PREFIX=both.PREFIX)
    bigger,valid = join(core,broad,forward["added"],paid["proof"],full)
    assert valid==set(forward["eligible"])
    joint = dict(paid["proof"])
    for k in forward["added"]:
        joint[k] = full[k.removeprefix(both.PREFIX)]
    bounds = [LEFT,FIRST,LAST,RIGHT]
    cuts = [PRIMARY[0],*bounds] if name=="primary" else [*bounds,RECENT[1]]
    curves,decisions,records = {},{},{}
    for mode,book,proof,shadow,ref in (("base",core,paid["proof"],watch,paid),
                                      ("extra",bigger,joint,forward,forward)):
        sources = shadow["accounts"] if mode=="base" else shadow["shadow"]
        chain.check_book(book,sources,market,grid)
        eligible = policy.shadow.labels(book,proof)
        assert eligible==set(ref["eligible"])
        for label,items in chain.cc.groups(book["tickets"]):
            held,chosen = policy.shadow.reserve(items,eligible,grid,exe)
            assert held=={q["event"] for q in sources[label]["accepted"]}
            original = ref["accounts"][label]
            actual = c.allocate(chosen,market,grid,sample_at=slice(None))
            curve = actual.pop("sampled_equity")
            assert not actual["skips"] and all(original[q]==v for q,v in actual.items())
            assert abs(original["highest"]-float(curve.max()))<1.e-7
            records.setdefault(label,{})[mode] = segments(grid,curve,cuts)
            if label=="all":
                decisions[mode] = snapshot(items,grid,proof,held,held & eligible)
                s,t = np.searchsorted(grid,[FIRST,LAST])
                curves[mode] = curve[s:t+1]/curve[s]
    return records,decisions,curves


def main(root):
    out = root/"okx26-mac-overlap-attribution.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = both.watch.prior.baseline()
    sources = [(policy.weeks.SOURCE,policy.weeks.SHA),(both.history.SOURCE,both.history.SHA),
               (SOURCE,SHA),(policy.shadow.SOURCE,policy.shadow.SHA)]
    watch,paid,forward,gates = docs = [p.archive(file,digest) for file,digest in sources]
    for doc in docs:
        assert all(doc[k]==result[k] for k in ("versions","risk","costs"))
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
    files = [previous.__file__,both.__file__,policy.__file__,policy.shadow.__file__,
             policy.shadow.seat.RULE,policy.weeks.__file__,previous.ext.__file__,chain.__file__,c.__file__]
    for path in map(Path,files):
        assert forward["sources"][path.name]==o.sha(path)
    result["inputs"].extend(digest for _,digest in sources)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,*files])})
    result["windows"] = dict(primary=PRIMARY,recent=RECENT)
    with tempfile.TemporaryDirectory() as folder:
        exe = policy.shadow.seat.build(Path(folder))
        audit = {}
        for name in result["windows"]:
            audit[name] = replay(name,start(name),watch["periods"][name],paid["periods"][name],
                                 forward["periods"][name],gates["periods"][name]["full"]["proof"],exe)
            result["periods"][name] = audit[name][0]
    result["relative"] = {label:bridge({n:v[0][label] for n,v in audit.items()}) for label in audit["primary"][0]}
    result["consistency"] = {}
    for mode in ("base","extra"):
        a,b = [audit[n][1][mode] for n in ("primary","recent")]
        u,v = [audit[n][2][mode] for n in ("primary","recent")]
        assert len(u)==len(v)==1+(LAST-FIRST)//o.FIVE
        result["consistency"][mode] = dict(overlap=reconcile(a,b,LEFT,RIGHT),weeks=reconcile(a,b,FIRST,LAST),
                                        marks=len(u),maximum_gap=float(np.abs(u-v).max()))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

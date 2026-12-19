"""Union the two independently confirmed lower-sweep contexts on a single V3 order.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_either_middle <directory>
Observers and shadow positions are held fixed during source-week deletion checks.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_dual_middle_capital as dual
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-dual-middle-okx26-20261219-v1"/"okx26-mac-dual-middle-capital.json.gz"
DIGEST = "063d692ca33f6053044e761dee95d20f6e0a4eb32cbdfd448738ce812addd86d"
cal = dual.cal


def qualify(data):
    """Keep each side bound to its own prior box. No next quote or fill outcome."""
    out = {}
    for k,v in data["proof"].items():
        assert v["ready"]<=v["crossing"]-o.QUARTER and v["crossing"]<v["decision"]
        assert v["bottom"]<v["upper"] and v["mid"]==(v["bottom"]+v["upper"])*.5
        assert v["close"]>=v["bottom"] and v["keep"]==(v["close"]>=v["mid"])
        if v["keep"]:
            out[k] = data["links"][k]
    assert out==data["parents"]
    return out


def union(single,dual_mode):
    a,b = qualify(single),qualify(dual_mode)
    for k in a.keys()&b.keys():
        assert all(single["proof"][k][key]==dual_mode["proof"][k][key] for key in ("decision","close"))
    return {**b,**a}


def compare(name,inputs,small,previous):
    saved,ref,_,market,grid = inputs
    times,weekly = small[5:7]
    assert (grid==times).all()
    # Strip only the supplemental namespace. Retain duplicate standing representatives.
    fixed = {k:[t for t in saved[k] if not t["event"].startswith(chain.PREFIX)]
             for k in ("tickets","alternative")}
    chain.check_book(fixed,previous["without_weekly"]["accounts"],market,grid)
    a,b = previous["single"],previous["dual"]
    for old in (a,b):
        book,copies = chain.extend(fixed,weekly,old["parents"])
        assert copies==old["copies"]
        chain.check_book(book,old["accounts"],market,grid)
    parents = union(a,b)
    added = {k:v for k,v in parents.items() if k not in a["parents"]}
    assert sorted(added)==previous["added"]
    merged,aliases = chain.extend(saved,weekly,added)
    total,copies = chain.extend(fixed,weekly,parents)
    assert copies==dict(a["copies"],**aliases)
    for key in ("tickets","alternative"):
        assert sorted(total[key],key=chain.cap.key)==sorted(merged[key],key=chain.cap.key)
    result = chain.evaluate(name,saved,weekly,ref,market,grid,added)
    chain.check_book(total,result["accounts"],market,grid)
    info = {k:b["reference"][k] for k in added}
    extra = dual.mac.pc.subset(weekly,set(added))
    details = dual.mac.fast.details(result,extra,info,market,grid)
    blocks = cal.blocks(total["tickets"])
    influence = {}
    for week,omit in sorted(blocks.items()):
        left = cal.settle(saved,omit,market,grid)
        right = cal.settle(merged,omit,market,grid)
        delta = {k:right[k]["end"]-left[k]["end"] for k in right}
        influence[week] = dict(before=left,after=right,delta=delta,removed=len(omit))
    summary = {k:cal.describe({w:v["delta"][k] for w,v in influence.items()}) for k in result["accounts"]}
    return dict(result,union=parents,shared=previous["shared"],extra=details,weeks=influence,summary=summary)


def main(root):
    path = root/"okx26-mac-either-middle.json.gz"
    if path.exists():
        raise FileExistsError(path)
    result,opening = dual.prior.baseline()
    small_state,small,_ = dual.mac.load(dual.mid.union.ROOT,dual.mid.union.SHA)
    source = p.archive(SOURCE,DIGEST)
    assert source["sources"][Path(dual.__file__).name]==o.sha(Path(dual.__file__))
    assert dual.prior.DIGEST in source["inputs"]
    assert all(result[k]==source[k]==small_state[k] for k in ("costs","risk","versions"))
    assert {k:tuple(v) for k,v in source["windows"].items()}==chain.WINDOWS
    result["inputs"].extend([DIGEST,*small_state["inputs"]])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,dual.__file__,dual.mac.__file__,
        dual.mac.fast.__file__,dual.prior.__file__,cal.__file__,chain.__file__,chain.cc.__file__,c.__file__])})
    for name in chain.WINDOWS:
        result["periods"][name] = compare(name,opening(name),small(name),source["periods"][name])
    with path.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

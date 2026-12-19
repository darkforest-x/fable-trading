"""Test chronological long-only admissions on all original Mac time frames.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_long_budget <directory>
A second, non-executable calculation bounds the required access to shorts.
Only aggregate weekly factors are retained, never a hindsight order sequence.
"""
from math import prod
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_half_runway as full
from . import mac_quality as q
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-half-runway-okx26-20261219-v1"/"okx26-mac-half-runway.json.gz"
SHA = "a2d3456d41f3c54c4ee6a80d7aea9ea2076046ad68544f1392b9abfc1f2e1d2c"
EPS = full.EPS


def eligible(items):
    """Sign of the actual Mac signal, inherited by both matching clocks."""
    directions = {t["event"]:t["side"] for t in items if not t["draw"]}
    assert all(directions[t["event"]]==t["side"] and t["side"] in (-1,1) for t in items)
    return {k for k,s in directions.items() if s==1}


def necessary(longs,original):
    """A settled block can use its full maximum only if shorts are allowed.

    With at most k such blocks, replace the k largest multiplicative ratios
    in the all-long optimum. A missing long block is equivalent to remaining
    flat. Unrestricted choices include sitting out or taking only longs.
    """
    def index(row):
        weeks = row["weekly"]["weeks"]
        keyed = {w["expiry"]:w["end"] for w in weeks}
        assert len(keyed)==len(weeks) and all(z>=c.CAPITAL-EPS for z in keyed.values())
        assert abs(c.CAPITAL*prod(z/c.CAPITAL for z in keyed.values())-row["end"])<EPS
        return keyed
    low,high = index(longs),index(original)
    assert low.keys()<=high.keys()
    ratios = [v/low.get(k,c.CAPITAL) for k,v in high.items()]
    assert all(v>=1-EPS for v in ratios)
    limits = [longs["end"]]
    for ratio in sorted(ratios,reverse=True):
        limits.append(limits[-1]*ratio)
    assert abs(limits[-1]-original["end"])<EPS
    # Guard against a floating-point ambiguity at the strict target boundary.
    assert all(abs(v-full.TARGET)>EPS for v in limits)
    count = next((i for i,z in enumerate(limits) if z>full.TARGET),None)
    return dict(blocks=len(high),required=count,ceilings=limits)


def main(root):
    out = root/"okx26-mac-long-budget.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = full.pace.load()
    earlier = p.archive(SOURCE,SHA)
    assert earlier["hindsight_only"] and full.pace.SOURCE in earlier["inputs"]
    assert all(result[k]==earlier[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in earlier["windows"].items()}==chain.WINDOWS
    old = full.earlier.old
    result["inputs"].append(SHA)
    result.update(windows=chain.WINDOWS)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,full.__file__,q.__file__,chain.__file__,
                              c.__file__,old.__file__,old.week.__file__,old.week.oracle.__file__,q.pc.__file__])})
    for name in chain.WINDOWS:
        book,ref,market,grid = start(name)
        keep = eligible(book["tickets"])
        record = q.audit(name,book,ref,market,grid,keep)
        subset = q.pc.subset(book,keep)
        alt = {chain.cap.key(t):t for t in subset["alternative"]}
        history = {}
        for label,items in chain.cc.groups(subset["tickets"]):
            prior = earlier["periods"][name][label]
            assert prior["original"]==ref[label]["end"] and prior["candidates"]==ref[label]["candidates"]
            actual = label in ("all","matched")
            row = old.check(items,alt,record["accounts"][label],market,grid,actual)
            assert row["end"]<=prior["end"]+EPS and row["peak"]<=prior["peak"]+EPS
            if actual:
                row["short_access"] = necessary(row,prior)
            history[label] = row
        info = history["all"]["short_access"]
        print(name,[round(v["end"],2) for v in history.values()],info["required"],info["blocks"],flush=True)
        result["periods"][name] = dict(record,hindsight_only=history)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

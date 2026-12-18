"""Bound the necessary profitable weeks on the first-arrival weekly V3 tape.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.week_frontier <directory>
Hindsight only. No terminal ticket result is known at a real decision clock.
"""
from collections import defaultdict
from pathlib import Path
import sys

from . import capital as c
from . import chart_attainable as oracle
from . import confirmation_capital as cc
from . import observe as o
from . import radar_capital as cap
from . import reclaim as x
from . import week_confirm as study


def frontier(blocks):
    """For a peak in week w, bank at most the best k earlier weekly factors.

    Settled flat or negative weeks add no positive growth. In the final week
    use its whole peak, even if that week ultimately loses money. All factors
    include the option to sit out. No state may straddle weekly boundaries.
    """
    n = len(blocks)
    prior = []
    levels = [c.CAPITAL]*(n+1)
    for row in blocks:
        assert c.CAPITAL<=row["end"]<=row["peak"]+1e-6
        high = row["peak"]
        best = sorted(prior,reverse=True)
        for k in range(n+1):
            if 0<k<=len(best):
                high *= best[k-1]
            levels[k] = max(levels[k],high)
        prior.append(row["end"]/c.CAPITAL)
    end = c.CAPITAL
    for factor in prior:
        end *= factor
    return dict(peak=levels[-1],end=end,limits=levels,
                minimum_profitable_prior_weeks=next((i for i,v in enumerate(levels) if v>100000.-1e-5),None))


def weekly(items,market,grid,full):
    blocks = defaultdict(list)
    for t in items:
        blocks[t["end_i"]].append(t)
    last,rows = 0,[]
    for at,group in sorted(blocks.items()):
        assert all(last<=t["i"]<t["last"]<=at for t in group)
        state = oracle.solve(group,[oracle.signed(t,market,grid) for t in group])
        rows.append(dict(expiry=int(grid[at]),n=len(group),peak=state["peak"],end=state["end"]))
        last = at
    result = frontier(rows)
    assert all(abs(result[k]-full[k])<1.e-5 for k in ("end","peak"))
    best = max(range(len(rows)),key=lambda i:rows[i]["end"])
    return dict(result,weeks=rows,removed=rows[best],without_strongest=frontier(rows[:best]+rows[best+1:]))


def main(root):
    out = root/"okx26-week-frontier.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,base,direct,earlier,fees,rolling = study.load()
    result.update(hindsight_only=True)
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,oracle.__file__])})
    for name in x.WINDOWS:
        ref = earlier[name]
        _,book,market,grid = study.opening(name,base[name],direct[name],ref,fees,rolling)
        alt = {cap.key(t):t for t in book["alternative"]}
        groups = {}
        for label,items in cc.groups(book["tickets"]):
            old = ref["accounts"][label]
            assert len(items)==old["bound"]["n"]==old["candidates"]
            value = oracle.verify(items,market,grid,alt,old["bound"])
            assert old["highest"]<=value["peak"]+1.e-5 and old["end"]<=value["end"]+1.e-5
            value.update(causal_end=old["end"],causal_peak=old["highest"],causal_dd=old["max_dd"])
            if label in ("all","matched"):
                value["frontier"] = weekly(items,market,grid,value)
            groups[label] = value
            witness = value["witness"]
            print(name,label,round(value["peak"],2),round(value["end"],2),witness["win"],witness["trades"],
                  value.get("frontier",{}).get("minimum_profitable_prior_weeks"),flush=True)
        result["periods"][name] = groups
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

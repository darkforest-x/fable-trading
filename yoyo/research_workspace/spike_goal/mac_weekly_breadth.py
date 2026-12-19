"""Exclude overly narrow weekly Mac watchlists without exposing a hindsight list.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_weekly_breadth <directory>
Credits use registered native settlement and M5 marks. They are strictly
diagnostic. No plan identity, hypothetical selection or future score is saved.
"""
from bisect import bisect_right
from collections import defaultdict
from math import exp, fsum
from pathlib import Path
import sys

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_day_room as day
from . import mac_winner_budget as bound
from . import observe as o
from . import peers as p

FILE = p.ROOT/"exp-spike-mac-winner-budget-okx26-20261219-v1"/"okx26-mac-winner-budget.json.gz"
SHA = "6fb93a939216c6bc2daac3316f73036d2be92a43dec932576bdaec349cbc9018"


def nonoverlap(intervals):
    """Maximum log credit for one symbol. At equal instants exits precede new admissions."""
    ends,best = [],[0.]
    for a,z,w in sorted(intervals,key=lambda r:r[1]):
        assert a<z and w>0
        prev = bisect_right(ends,a)
        best.append(max(best[-1],best[prev]+w))
        ends.append(z)
    return best[-1]


def envelope(rows,weeks):
    """Sum top per-symbol schedules by week, relaxing cross-week collisions.

    Each symbol's positive settlement credits dominate any feasible subset
    restricted to that name. Credits already allow transient profit on the
    other seat. Removing conflicts across names and week boundaries can
    only raise the bound. Charge every active week independently, even
    when the best set could not have been selected until later.
    """
    parts = defaultdict(list)
    for a,z,s,k,w in rows:
        parts[weeks[k],s].append((a,z,w))
    by_week = defaultdict(list)
    for (week,_),intervals in parts.items():
        by_week[week].append(nonoverlap(intervals))
    # Marginal credits by rank, aggregated across all weeks.
    marginal = defaultdict(list)
    for credits in by_week.values():
        for rank,w in enumerate(sorted(credits,reverse=True)):
            marginal[rank].append(w)
    limit = max(c.SLOTS,len(marginal))
    line = np.cumsum([0.]+[fsum(marginal[j]) for j in range(limit)])
    all_pairs = sorted((v for values in by_week.values() for v in values),reverse=True)
    total = np.cumsum([0.]+all_pairs)
    assert abs(total[-1]-line[-1])<1.e-8
    return line,total


def measure(items,market,grid,ref,prior):
    assert all(ref[k]==v for k,v in prior["original"].items())
    paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in items}
    rows,bonus,d = bound.credits(items,paths)
    assert len(rows)==prior["winners"] and exp(bonus)==prior["peak_factor"] and d==prior["admission_factor"]
    weeks = {}
    for t in items:
        signal = int(grid[t["i"]-1])
        assert signal==t["time"]-o.FIVE and t["event"] not in weeks
        weeks[t["event"]] = day.pace.week_window(signal)["week"]
    line,total = envelope(rows,weeks)
    # Retain the prior two-slot restriction as an independent upper bound.
    unrestricted = prior["counts"]["all"]["log_upper"][-1]
    line,total = [np.minimum(a,unrestricted) for a in (line,total)]
    end = c.CAPITAL*np.exp(line+bound.ROUND_UP)
    assert ref["end"]<=end[-1] and ref["highest"]<=end[-1]*exp(bonus)
    return dict(weeks=len(set(weeks.values())),proposals=len(items),winners=len(rows),
                original=prior["original"],peak_factor=exp(bonus),
                weekly_cap=bound.threshold(line,0.),weekly_peak=bound.threshold(line,bonus),
                pair_count=bound.threshold(total,0.),pair_peak=bound.threshold(total,bonus),
                two_end=float(end[c.SLOTS]),two_peak=float(end[c.SLOTS]*exp(bonus)),
                ceilings=end.tolist())


def main(root):
    path = root/"okx26-mac-weekly-breadth.json.gz"
    if path.exists():
        raise FileExistsError(path)
    result,start,_ = day.m.restore(day.pool.LEDGER)
    old = p.archive(FILE,SHA)
    assert old["hindsight_only"] and old["target"]==bound.TARGET
    assert old["sources"][Path(bound.__file__).name]==o.sha(Path(bound.__file__))
    assert all(result[k]==old[k] for k in ("costs","risk","versions","inputs"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    result.update(hindsight_only=True,target=bound.TARGET,windows=chain.WINDOWS)
    result["inputs"].append(SHA)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,bound.__file__,day.pace.__file__,
            day.m.__file__,day.pool.__file__,chain.__file__,chain.cc.__file__,chain.mk.__file__,o.__file__,c.__file__])})
    for name in chain.WINDOWS:
        book,ref,market,grid = start(name)
        data = {}
        for label,items in chain.cc.groups(book["tickets"]):
            row = measure(items,market,grid,ref[label],old["periods"][name][label])
            data[label] = row
            print(name,label,row["weeks"],round(row["two_end"],2),round(row["two_peak"],2),
                  row["weekly_cap"]["minimum"],row["pair_count"]["minimum"],flush=True)
        result["periods"][name] = data
    with path.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

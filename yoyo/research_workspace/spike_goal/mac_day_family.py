"""Hindsight-only capacity of shared daily switches for each top-level M family.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_day_family <directory>
Every family may independently accept or ignore all proposals for a NY day.
Active families fill all compatible vacancies in any order. Preserve legacy
positions. No path, future selection or trading policy is emitted.
"""
from collections import Counter, defaultdict
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_day_direction as old
from . import mac_half_follow as scope
from . import observe as o
from . import peers as p


def family(t):
    tag,sep,_ = t["model"].partition("-")
    assert sep and tag in ("M1","M2","M3","M4")
    return tag


def routes(clocks,by_time,items):
    members = {j:family(items[j]) for at in clocks for j in by_time[at]}
    bits = {k:1<<i for i,k in enumerate(sorted(set(members.values())))}
    for mask in range(1<<len(bits)):
        result = {}
        for at in clocks:
            batch = [j for j in by_time[at] if bits[members[j]]&mask]
            if batch:
                result[at] = batch
        yield result


def solve(items,paths,sizes,dates):
    """Reuse the tested day boundary and carry logic with a different partition."""
    counts = defaultdict(set)
    for t in items:
        counts[dates[t["i"]]].add(family(t))
    result = scope.scoped(old.solve,routes=routes)(items,paths,sizes,dates)
    hist = Counter(map(len,counts.values()))
    assert result["days"]==sum(hist.values())
    assert result.pop("two_sided_dates")==hist[2]
    return dict(result,families_per_day=dict(hist),families=dict(Counter(map(family,items))))


def main(root):
    out = root/"okx26-mac-day-family.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = old.base.load()
    before = p.archive(old.SOURCE,old.DIGEST)
    assert before["hindsight_only"] and before["sources"]["mac_day_bound.py"]==o.sha(Path(old.base.__file__))
    assert all(before[k]==result[k] for k in ("versions","inputs","costs","risk"))
    result["inputs"].append(old.DIGEST)
    result.update(windows=chain.WINDOWS)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,old.__file__,old.base.__file__,scope.__file__])})
    for name in chain.WINDOWS:
        book,ref,market,grid = start(name)
        record = {}
        for label,items in chain.cc.groups(book["tickets"]):
            paths = [old.base.hull.signed(t,market,grid) for t in items]
            sizes = [old.base.priority.exposure(t,market) for t in items]
            assert all(grid[t["i"]]==t["time"] for t in items)
            dates = {t["i"]:old.base.date_of(t["time"]) for t in items}
            row = solve(items,paths,sizes,dates)
            prior = before["periods"][name][label]
            assert all(row[k]==prior[k] for k in ("days","clocks"))
            assert all(row[k]>=prior[k]-1.e-5 for k in ("peak","end"))
            assert all(ref[label][k]==v for k,v in prior["mandatory"]["original"].items())
            record[label] = dict(row,prior=prior)
            print(name,label,round(row["peak"],2),round(row["end"],2),row["boundary_width"],row["relaxations"],flush=True)
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Upper bound on catch-up after each settled NY week, with hindsight only.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_half_runway <directory>
No chronology, allocation, sizing or trade plan is changed. All remaining
positions are granted perfect foresight, ignoring the drawdown constraint.
"""
from collections import defaultdict
from math import log,prod
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_goal_pace as pace
from . import mac_half_summer as earlier
from . import observe as o
from . import peers as p

PRIOR = p.ROOT/"exp-spike-mac-half-summer-okx26-20261219-v1"/"okx26-mac-half-summer.json.gz"
SHA = "53ed7feff7317d80f5cc4bbec60f8b05a440351e2a48e5108e2dc6e630c5da64"
TARGET = 100000.
EPS = 1.e-5


def limits(weeks,ends,total,actual):
    """Each boundary is flat. Sizing is homogeneous in equity. No result enters any signal."""
    assert len(weeks)==len(ends)>0
    ceilings = [r["end"]/c.CAPITAL for r in weeks]
    assert all(0<v<=r["end"]+EPS for r,v in zip(weeks,ends))
    rolled = c.CAPITAL
    checkpoints = []
    for j,(r,v) in enumerate(zip(weeks,ends)):
        rolled *= v/c.CAPITAL
        remaining = prod(ceilings[j+1:])
        top = rolled*remaining
        previous = checkpoints[-1]["upper"] if j else total
        assert top<=previous+EPS
        checkpoints.append(dict(expiry=r["expiry"],settled=rolled,minimum_equity=TARGET/remaining,
                                upper=top,margin=top-TARGET))
    assert abs(prod(ceilings)*c.CAPITAL-total)<EPS and abs(rolled-actual)<EPS
    failure = next((j for j,r in enumerate(checkpoints,1) if r["upper"]<TARGET-EPS),None)
    if total<TARGET-EPS:
        failure = 0
    return dict(first_excluded=failure,checkpoints=checkpoints,
                required_log_share=log(TARGET/c.CAPITAL)/log(total/c.CAPITAL) if total>c.CAPITAL else None)


def prefixes(items,market,grid,account,full):
    """Reconcile every independently allocated block to the frozen account before multiplication."""
    blocks = defaultdict(list)
    for t in items:
        blocks[int(grid[t["end_i"]])].append(t)
    weeks = full["weekly"]["weeks"]
    assert sorted(blocks)==[r["expiry"] for r in weeks]
    taken,ends,events = [],[],account["accepted"]
    scaled = 1.
    for group in (blocks[r["expiry"]] for r in weeks):
        one = c.allocate(group,market,grid)
        for row in one["accepted"]:
            old = events[len(taken)]
            assert old["event"]==row["event"]
            for k in ("net","equity","risk"):
                assert abs(row[k]*scaled-old[k])<EPS
            taken.append(row["event"])
        ends.append(one["end"])
        scaled *= ends[-1]/c.CAPITAL
    assert len(taken)==len(events)
    return limits(weeks,ends,full["end"],account["end"])


def main(root):
    out = root/"okx26-mac-half-runway.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = pace.load()
    prior = p.archive(PRIOR,SHA)
    assert prior["hindsight_only"] and pace.SOURCE in prior["inputs"]
    assert all(result[k]==prior[k] for k in ("versions","risk","costs"))
    result.update(hindsight_only=True,windows=chain.WINDOWS)
    result["inputs"].append(SHA)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,earlier.__file__,earlier.old.__file__,
                         earlier.old.week.__file__,earlier.old.week.oracle.__file__,c.__file__,chain.fv.__file__])})
    for name in chain.WINDOWS:
        book,ref,market,grid = start(name)
        alt = {chain.cap.key(t):t for t in book["alternative"]}
        records = {}
        groups = dict(chain.cc.groups(book["tickets"]))
        for label,items in groups.items():
            actual = label in ("all","matched")
            if not actual:
                assert {t["event"] for t in items}=={t["event"] for t in groups["matched"]}
            row = earlier.old.check(items,alt,ref[label],market,grid,actual)
            if name==earlier.old.PERIOD:
                old = prior["periods"][name][label]
                assert all(old[k]==v for k,v in row.items())
            if actual:
                row["sensitivity"] = earlier.sensitivity(row["weekly"]["weeks"])
                row["runway"] = prefixes(items,market,grid,ref[label],row)
            records[label] = row
            print(name,label,round(row["original"],2),round(row["end"],2),
                  row.get("runway",{}).get("first_excluded"),flush=True)
        result["periods"][name] = records
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

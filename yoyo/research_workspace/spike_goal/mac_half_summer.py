"""Recheck the known summer bottleneck with the larger M30 opportunity set.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_half_summer <directory> <M30 SHA>
This is an exclusion diagnostic. Neither profitable events nor optimal paths
are saved, and no entries use these future observations.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as half
from . import mac_two_summer as old
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-add-half-okx26-20261219-v1"/"okx26-mac-add-half-capital.json.gz"
PRIOR = p.ROOT/"exp-spike-mac-two-summer-okx26-20261219-v1"/"okx26-mac-two-summer.json.gz"
DIGEST = "a00f59471bd64e98fc855cd7ef848a3675c9a811650b4eb412f7c4c2efd25cc9"


def sensitivity(rows):
    """Omit each full expiry block in turn, leaving its starting equity untouched."""
    total = old.week.frontier(rows)
    tests = [old.week.frontier(rows[:i]+rows[i+1:]) for i in range(len(rows))]
    assert all(case[k]<=total[k]+1e-5 for case in tests for k in ("peak","end"))
    return dict(n=len(tests),miss_peak=sum(r["peak"]<=100000 for r in tests),
                miss_end=sum(r["end"]<=100000 for r in tests),
                worst_peak=min(r["peak"] for r in tests),worst_end=min(r["end"] for r in tests))


def main(root,digest):
    out = root/"okx26-mac-half-summer.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = p.archive(SOURCE,digest)
    prior = p.archive(PRIOR,DIGEST)
    result,opening,_,_ = half.load()
    assert all(prior[k]==data[k]==result[k] for k in ("risk","costs","versions"))
    assert half.POOL in prior["inputs"] and half.POOL in data["inputs"] and prior["hindsight_only"]
    name = old.PERIOD
    assert prior["windows"][name]==data["windows"][name]==[o.millis("2025-06-01"),o.millis("2025-12-01")]
    result.update(windows=prior["windows"],hindsight_only=True)
    result["inputs"].extend([digest,DIGEST])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,old.__file__,old.week.__file__,
                                    old.week.oracle.__file__,c.__file__,chain.fv.__file__])})
    base,before,market,grid = opening(name)
    extra = data["early"][name]
    half.pool.verify_marks(extra,market,grid)
    book,meta = half.add.merge(base,extra,half.pool.eligible,prefix=half.PREFIX,verify=half.audit)
    ref = data["periods"][name]
    assert all(ref[k]==v for k,v in meta.items())
    chain.check_book(book,ref["accounts"],market,grid)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    groups = dict(chain.cc.groups(book["tickets"]))
    for label in ("random1","random2"):
        assert {t["event"] for t in groups[label]}=={t["event"] for t in groups["matched"]}
    results = {}
    for label,items in groups.items():
        baseline = prior["periods"][name][label]
        assert baseline["original"]==before[label]["end"] and baseline["relaxed"]==before[label]["bound"]["peak"]
        row = old.check(items,alt,ref["accounts"][label],market,grid,label in ("all","matched"))
        assert all(row[k]+1e-5>=baseline[k] for k in ("peak","end"))
        row.update(prior_peak=baseline["peak"],prior_end=baseline["end"])
        if "weekly" in row:
            row["sensitivity"] = sensitivity(row["weekly"]["weeks"])
        print(label,len(items),round(row["peak"],2),round(row["end"],2),row["terminal_path"]["trades"],
              row["terminal_path"]["win"],row.get("sensitivity"),flush=True)
        results[label] = row
    result["periods"][name] = results
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

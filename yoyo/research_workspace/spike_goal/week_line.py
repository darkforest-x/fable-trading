"""Choose the weekly lower sweep only when the first decision still holds that extension.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.week_line <directory>
Reconcile the completed NY day and pre-quote decision before filtering.
"""
from pathlib import Path
import sys

from . import capital as c
from . import local_four_omit as omit
from . import observe as o
from . import peers as p
from . import reclaim as x
from . import week_confirm as study
from . import week_inside as inside
from . import week_lower as lower

INPUT = p.ROOT/"exp-spike-week-inside-okx26-20261219-v1"/"okx26-week-inside.json.gz"
SHA = "a004379dce1ba87577d93428c74b8ab302015e4517c504c87866d46f9621a3cc"


def held(row,check):
    """Mac V19WeekRange.lower1618 uses only completed Monday high and low."""
    assert row["t"]==check["signal"] and row["close"]==check["price"]
    assert inside.decide(row,check)==check
    line = check["low"]-.618*(check["high"]-check["low"])
    return row["close"]>line


def main(root):
    out = root/"okx26-week-line.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,base,direct,earlier,fees,rolling = study.load()
    feeds = lower.sources(result)
    reference = p.archive(inside.REF,inside.SHA)
    evidence = p.archive(INPUT,SHA)
    assert result["inputs"]==reference["inputs"] and evidence["inputs"]==result["inputs"]+[inside.SHA]
    result["inputs"].extend([inside.SHA,SHA])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,inside.__file__,omit.__file__])})
    for name in x.WINDOWS:
        book,market,grid,_,tags = lower.opening(name,base,direct,earlier,fees,rolling,feeds)
        old = reference["periods"][name]
        checks = evidence["periods"][name]["checks"]
        assert sorted(tags)==sorted(checks)==old["tags"]
        assert lower.evaluate(name,book,old["base"],market,grid,tags)==old["lower"]
        keep = {k:r for k,r in tags.items() if held(r,checks[k])}
        line = lower.evaluate(name,book,old["lower"],market,grid,keep)
        removed = set(tags)-set(keep)
        for label,account in line["accounts"].items():
            account["effect"] = omit.effect(old["lower"]["accounts"][label],account,removed)
        result["periods"][name] = dict(kept=sorted(keep),line=line)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

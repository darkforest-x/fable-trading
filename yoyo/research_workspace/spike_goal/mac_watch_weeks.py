"""Delete each native source week once from both daily-watch comparison arms.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_watch_weeks <directory>
Retain all previous market observations. A matched draw belongs to the week of
its actual signal even if the control entry itself is in another week.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_daily_watch as watch
from . import mac_reclaim_calendar as cal
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-daily-watch-okx26-20261219-v1"/"okx26-mac-daily-watch.json.gz"
SHA = "5c7e3d99636761fa514eab07786b9e80d3bf001a781a035fbc7f0475f40da9f2"


def recover(base,broad,added):
    """Route same-contract representatives only once, preserving control membership."""
    keys = {k[len(watch.PREFIX):] for k in added if k.startswith(watch.PREFIX)}
    assert len(keys)==len(added)
    out = {kind:base[kind]+[dict(t,event=watch.PREFIX+t["event"]) for t in broad[kind] if t["event"] in keys]
           for kind in ("tickets","alternative")}
    assert {t["event"] for t in out["tickets"] if not t["draw"] and t["event"].startswith(watch.PREFIX)}==set(added)
    return out


def evaluate(inputs,expected,lookup):
    base,ref,broad,market,grid = inputs
    assert watch.qualify(broad["tickets"],lookup,grid)==expected["proof"]
    joined = recover(base,broad,expected["added"])
    chain.check_book(joined,expected["accounts"],market,grid)
    blocks = cal.blocks(joined["tickets"])
    funded = {a["event"]:a["net"] for a in expected["accounts"]["all"]["accepted"]
              if a["event"] in expected["added"]}
    weeks = {}
    for w,omit in sorted(blocks.items()):
        before = cal.settle(base,omit,market,grid)
        after = cal.settle(joined,omit,market,grid)
        delta = {k:r["end"]-before[k]["end"] for k,r in after.items()}
        direct = sum(funded[k] for k in sorted(omit & funded.keys()))
        weeks[w] = dict(before=before,after=after,delta=delta,removed=len(omit),
                        removed_extra=len(omit.intersection(expected["added"])),direct=direct)
    actual = expected["accounts"]["all"]
    assert abs(sum(r["direct"] for r in weeks.values())-actual["impact"]["net"])<1.e-6
    summary = {k:cal.describe({w:r["delta"][k] for w,r in weeks.items()}) for k in ref}
    return dict(weeks=weeks,summary=summary,original=ref["all"]["end"],combined=actual["end"])


def main(root):
    out = root/"okx26-mac-watch-weeks.json.gz"
    if out.exists():
        raise FileExistsError(out)
    record = p.archive(SOURCE,SHA)
    result,start = watch.prior.baseline()
    assert watch.native.DIGEST in record["inputs"]
    assert record["sources"]["mac_daily_watch.py"]==o.sha(Path(watch.__file__))
    assert all(result[k]==record[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in record["windows"].items()}==chain.WINDOWS
    result["inputs"].append(SHA)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,watch.__file__,cal.__file__,c.__file__])})
    lookup = watch.calendar(record["daily"]["watch"])
    for name in chain.WINDOWS:
        data = evaluate(start(name),record["periods"][name],lookup)
        result["periods"][name] = data
        print(name,data["summary"]["all"],flush=True)
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

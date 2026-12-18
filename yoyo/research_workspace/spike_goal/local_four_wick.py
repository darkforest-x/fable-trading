"""Apply only the Mac extreme-wick change to the shared local and four-hour study.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_four_wick <directory>
A replacement that reuses the old ID still has two separate receipts.
"""
from pathlib import Path
import sys

from . import capital as c
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import local_calendar as cal
from . import local_four_omit as omit
from . import local_four_stress as prior
from . import local_paired_costs as costs
from . import local_plus_four as mix
from . import local_wick_capital as wick
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x

INPUT = p.ROOT/"exp-spike-local-wick-okx26-20261219-v1"/"okx26-local-wick-capital.json.gz"
SHA = "e552a4530745364a4a70c3d20652b9f86173bd48d6bb861fabfd53581a409d23"


def rebuild(local,change):
    ids = {t["event"] for t in local["tickets"] if not t["draw"]}
    keep = ids-set(change["removed"])
    assert len(keep)==change["common"] and ids-keep==set(change["removed"])
    new = change["increment"]
    assert new["window"]==local["window"]
    assert {t["event"] for t in new["tickets"] if not t["draw"]}==set(change["added"])
    return dict(wick.combine(local,new,keep),window=local["window"])


def bridge(before,after,change):
    """Reconcile removals, newly priced tickets, and capacity effects on unchanged orders."""
    a,b = ({r["event"]:r["net"] for r in v["accepted"]} for v in (before,after))
    old,new = set(change["removed"]),set(change["added"])
    removed = {k:a[k] for k in sorted(old&a.keys())}
    added = {k:b[k] for k in sorted(new&b.keys())}
    unchanged_a,unchanged_b = a.keys()-old,b.keys()-new
    assert not (unchanged_a&new or unchanged_b&old)
    freed = {k:b[k] for k in sorted(unchanged_b-unchanged_a)}
    lost = {k:a[k] for k in sorted(unchanged_a-unchanged_b)}
    resized = sum(b[k]-a[k] for k in sorted(unchanged_a&unchanged_b))
    delta = after["end"]-before["end"]
    assert abs(delta+sum(removed.values())-sum(added.values())-sum(freed.values())+sum(lost.values())-resized)<1e-6
    return dict(removed=removed,added=added,freed=freed,lost=lost,resized=resized,delta=delta)


def combine(local,four,ref):
    items,alt,aliases = mix.combine(local,four)
    drop = omit.omitted(items)
    assert sorted(drop)==ref["removed"] and not aliases
    return dict(cc.groups([t for t in items if t["event"] not in drop])),alt


def compare(name,local,four,change,ref,fees,rolling):
    revised = rebuild(local,change)
    assert mix.data_keys(local)==mix.data_keys(revised)
    market,grid = (uc.marks(local,rolling) if name=="recent" else
                   dc.market_for(name,local["instruments"],fees))
    before,base_alt = combine(local,four,ref)
    after,alt = combine(revised,four,ref)
    wick_alt = {cap.key(t):t for t in revised["alternative"]}
    records = {}
    for label,items in after.items():
        v = ref["groups"][label]
        base = fv.value(before[label],base_alt,market,grid)
        assert all(base[k]==v[k] for k in base)
        assert [t for t in before[label] if t["event"].startswith("V3/")]==[
            t for t in items if t["event"].startswith("V3/")]
        both = [t for t in dict(cc.groups(revised["tickets"]))[label] if t["event"].startswith(cal.ARM+"/")]
        check = fv.value(both,wick_alt,market,grid)
        expected = change["groups"][label][cal.ARM]
        assert all(check[k]==expected[k] for k in check)
        left = fv.value([t for t in items if t["event"].startswith(cal.ARM+"/")],alt,market,grid)
        now = mix.capital(name,items,alt,market,grid,left)
        now.update(prior_end=v["end"],prior_dd=v["max_dd"],local_end=left["end"],
                   effect=bridge(v,now,change))
        if name=="recent":
            now["day"] = prior.day(items,now,market,grid)
        records[label] = now
    paired = costs.pairs(after,{t["event"] for t in after["matched"]})
    return dict(groups=records,paired=paired)


def main(root):
    out = root/"okx26-local-four-wick.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,local,four,_,_,fees,rolling = mix.load()
    reference = p.archive(prior.INPUT,prior.DIGEST)
    wick_book = p.archive(INPUT,SHA)
    assert result["inputs"]==reference["inputs"][:-2]
    assert all(result[k]==reference[k]==wick_book[k] for k in ("risk","costs","versions"))
    result["inputs"].extend([prior.DIGEST,SHA])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,mix.__file__,prior.__file__,
                                     omit.__file__,wick.__file__,costs.__file__])})
    for name in x.WINDOWS:
        record = compare(name,local[name],four[name],wick_book["periods"][name],
                         reference["periods"][name],fees,rolling)
        result["periods"][name] = record
        a = record["groups"]["all"]
        print(name,a["candidates"],a["trades"],a["win"],round(a["max_dd"]*100,2),
              [round(v["end"],2) for v in record["groups"].values()],round(a["bound"]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

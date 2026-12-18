"""Remove the preidentified VVV exposure before slot assignment, leaving all other orders fixed.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_plus_four_vvv <directory>
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_pooled as cp
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import four_concentration as fc
from . import local_calendar as cal
from . import local_plus_four as mix
from . import observe as o
from . import peers as p
from . import recent_capital as uc
from . import reclaim as x

ORIGINAL = p.ROOT/"exp-spike-local-plus-four-okx26-20261219-v1"/"okx26-local-plus-four.json.gz"
SHA = "610668598303d2158ebf0f4a63f0d3861ad21064cb2c92696b765f19f6c2b7a1"


def retained(items):
    symbols = {t["event"]:t["symbol"] for t in items if not t["draw"]}
    assert all(t["symbol"]==symbols[t["event"]] for t in items)
    return {event for event,symbol in symbols.items() if symbol!=fc.OMITTED}


def period(name,local,four,prior,fees,rolling):
    raw,alt,aliases = mix.combine(local,four)
    assert aliases==prior["duplicates"]
    tickets = [t for t in raw if t["event"] not in aliases]
    keep = retained(tickets)
    market,grid = (uc.marks(local,rolling) if name=="recent" else
                   dc.market_for(name,local["instruments"],fees))
    groups = {}
    for label,items in cc.groups(tickets):
        ref = prior["groups"][label]
        assert cal.split(name,items,market,grid,ref)==ref["calendar"]
        value = fc.stress(items,alt,market,grid,ref)
        kept = [t for t in items if t["event"] in keep]
        if label=="matched":
            matched = {t["event"] for t in kept}
        if label.startswith("random"):
            assert matched=={t["event"] for t in kept}
        assert len(kept)==value["candidates"]
        assert all(t["event"] in keep for t in value["accepted"])
        if len(kept)==len(items):
            assert all(value[k]==ref[k] for k in ("accepted","max_dd","end","components"))
        groups[label] = dict(value,calendar=cal.split(name,kept,market,grid,value),source=cp.breakdown(value))
    return groups


def main(root):
    out = root/"okx26-local-plus-four-vvv.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,local,four,_,_,fees,rolling = mix.load()
    original = p.archive(ORIGINAL,SHA)
    assert original["sources"]==result["sources"] and original["inputs"]==result["inputs"]
    result["inputs"].append(SHA)
    result["omitted"] = fc.OMITTED
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,fc.__file__])})
    for name in x.WINDOWS:
        groups = period(name,local[name],four[name],original["periods"][name],fees,rolling)
        result["periods"][name] = groups
        a = groups["all"]
        print(name,a["trades"],a["win"],round(100*a["max_dd"],2),[round(v["end"],2) for v in groups.values()],
              round(a["removed_contribution"],2),round(a["reallocation"],2),
              len(a["delta"]["displaced"]),len(a["delta"]["indirect"]),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

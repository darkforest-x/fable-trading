"""Evaluate a prior four-hour M4-A ablation inside a shared account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_four_omit <directory>
Use only the source and model known at order creation. No outcome-based symbol edits.
"""
from pathlib import Path
import sys

from . import capital as c
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import local_calendar as cal
from . import local_plus_four as mix
from . import local_plus_four_vvv as v
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

BASE = p.ROOT/"exp-spike-demand-ablation-okx26-20261219-v1"/"okx26-demand-ablation.json.gz"
DIGEST = "d6d99c4e3b1ebf08c7f63527fc2cf36e71bd5d75d21364fab7ee3ce1109ffeb7"


def omitted(items):
    return {t["event"] for t in items if t["event"].startswith("V3/") and t["model"]=="M4-A"}


def effect(before,after,removed):
    lost = {a["event"]:a["net"] for a in before["accepted"]}
    taken = {a["event"]:a["net"] for a in after["accepted"]}
    assert not removed.intersection(taken)
    direct = sum(u for k,u in lost.items() if k in removed)
    unblocked = sum(u for k,u in taken.items() if k not in lost)
    displaced = sum(u for k,u in lost.items() if k not in removed and k not in taken)
    resized = sum(u-lost[k] for k,u in taken.items() if k in lost)
    change = rc.delta(before,after,set())
    assert abs(change["delta"]+direct-unblocked+displaced-resized)<1e-6
    return dict(change,omitted_net=direct,freed_net=unblocked,other_lost=displaced,resized=resized,
                omitted_funded=sorted(lost.keys()&removed),prior_end=before["end"],prior_dd=before["max_dd"])


def period(name,local,four,prior,left,right,fees,rolling):
    tickets,alt,aliases = mix.combine(local,four)
    assert not aliases and aliases==prior["duplicates"]
    drop = omitted(tickets)
    assert not mix.cp.representatives([t for t in tickets if t["event"] not in drop])
    market,grid = (uc.marks(local,rolling) if name=="recent" else
                   dc.market_for(name,local["instruments"],fees))
    groups = {}
    for label,items in cc.groups(tickets):
        ref = prior["groups"][label]
        actual = fv.value(items,alt,market,grid)
        assert all(actual[k]==ref[k] for k in actual)
        kept = [t for t in items if t["event"] not in drop]
        assert omitted(items)=={t["event"] for t in items}&drop
        if label=="matched":
            matched = {t["event"] for t in kept}
        if label.startswith("random"):
            assert matched=={t["event"] for t in kept}
        for arm,single in ((cal.ARM,left[label]),("V3",right[label])):
            alone = fv.value([t for t in kept if t["event"].startswith(arm+"/")],alt,market,grid)
            assert all(alone[k]==single[k] for k in alone)
        now = mix.capital(name,kept,alt,market,grid,left[label])
        assert now["bound"]["peak"]<=ref["bound"]["peak"]+1e-5
        groups[label] = dict(now,effect=effect(ref,now,drop),local_end=left[label]["end"],
                             four_end=right[label]["end"])
    return dict(removed=sorted(drop),groups=groups)


def main(root):
    out = root/"okx26-local-four-omit.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,local,four,left,_,fees,rolling = mix.load()
    prior = p.archive(v.ORIGINAL,v.SHA)
    right = p.archive(BASE,DIGEST)
    assert result["sources"]==prior["sources"] and result["inputs"]==prior["inputs"]
    assert all(right[k]==result[k] for k in ("risk","costs","versions"))
    result["inputs"].extend([v.SHA,DIGEST])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,v.__file__,rc.__file__])})
    for name in x.WINDOWS:
        b = period(name,local[name],four[name],prior["periods"][name],left[name]["15m"][cal.ARM],
                   right["periods"][name]["4H"]["V3"],fees,rolling)
        a = b["groups"]["all"]
        print(name,len(b["removed"]),a["trades"],a["win"],round(100*a["max_dd"],2),
              [round(g["end"],2) for g in b["groups"].values()],round(a["bound"]["peak"],2),flush=True)
        result["periods"][name] = b
    result["overlap"] = {label:cal.overlap(*(result["periods"][n]["groups"][label]["calendar"]
                                              for n in ("primary","recent"))) for label,_ in cc.groups([])}
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

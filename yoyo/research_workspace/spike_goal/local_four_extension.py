"""Add the entire fixed-H1 single-side lower-sweep M1-C cohort to a common budget.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_four_extension <directory>
All actual and paired receipts are fixed. The selected day is observed only after allocation.
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_capacity as mk
from . import chart_pooled as cp
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_warning as fw
from . import local_calendar as cal
from . import local_four_omit as study
from . import local_four_stress as stress
from . import local_lower as ll
from . import local_plus_four as mix
from . import lower_paid as lp
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc
from . import waves_pooled as wp

SINGLE = "V4.2"


def select(feed,name,book):
    rows = {r["event"]:r for b in feed["batches"] if b["period"]==name for r in b["rows"]
            if r["arm"]==SINGLE and "levels" in r and r["model"]=="M1-C"}
    items = [t for t in book["tickets"] if t["model"]=="M1-C" and t["event"].startswith(SINGLE+"/")]
    tags = lp.classified(rows,items)
    return [t for t in items if t["event"] in tags],tags


def period(name,local,four,book,feed,prior,paid,fees,rolling):
    original,alt,aliases = mix.combine(local,four)
    assert not aliases and mix.data_keys(local)==mix.data_keys(book)
    drop = study.omitted(original)
    assert sorted(drop)==prior["removed"]
    base = [t for t in original if t["event"] not in drop]
    extra,tags = select(feed,name,book)
    alt.update({cap.key(t):t for t in book["alternative"] if t["event"] in tags})
    assert cc.targets(extra)==paid["payments"]
    market,grid = (uc.marks(local,rolling) if name=="recent" else
                   dc.market_for(name,local["instruments"],fees))
    duplicates,groups = wp.lists(base+extra)
    records = {}
    for label,items in groups.items():
        ref = prior["groups"][label]
        for tickets,expected in ((base,ref),(extra,paid["accounts"][label])):
            actual = fv.value(dict(cc.groups(tickets))[label],alt,market,grid)
            assert all(actual[k]==expected[k] for k in actual)
        now = fv.value(items,alt,market,grid)
        if label=="all":
            raw = fv.value([t for t in base+extra if not t["draw"]],alt,market,grid)
            assert all(raw[k]==now[k] for k in ("accepted","max_dd","end","highest"))
        paths = {t["event"]:mk.fractions(t,market,grid) for t in items}
        upper = mk.compute(items,paths)
        assert now["highest"]<=upper["peak"]+1e-6 and now["end"]<=upper["end"]+1e-6
        funded = {a["event"] for a in now["accepted"]}
        tagged = [dict(t,draw=0) for t in items if t["event"] in funded&tags]
        paid_now = cc.targets(tagged)["all"]
        effect = rc.delta(ref,now,tags)
        assert effect["added"]==paid_now["n"]
        terms = cal.split(name,items,market,grid,now)
        now.update(calendar=terms,paid=paid_now,impact=effect,source=cp.breakdown(now),bound=upper,
                   prior_end=ref["end"],prior_dd=ref["max_dd"],attribution=fw.attribution(now,items,grid))
        if name=="recent":
            now["day"] = stress.day(items,now,market,grid)
        records[label] = now
    return dict(eligible=sorted(tags),duplicates=duplicates,groups=records)


def main(root):
    out = root/"okx26-local-four-extension.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,_,books,fees,rolling = d.load()
    _,local = ll.load_local("15m",result)
    prior = p.archive(stress.INPUT,stress.DIGEST)
    paid = p.archive(ll.PAID,ll.PAID_HASH)
    feed = p.archive(*ll.FIXED["15m"])
    for ledger in (prior,paid):
        assert all(result[k]==ledger[k] for k in ("risk","versions","costs"))
    result["inputs"].extend([stress.DIGEST,ll.PAID_HASH,ll.FIXED["15m"][1]])
    result["sources"] = {q.name:o.sha(q) for q in map(Path,[__file__,c.__file__,cal.__file__,mix.__file__,
                         study.__file__,stress.__file__,wp.__file__,lp.__file__,mk.__file__,fv.__file__,d.__file__])}
    for name in x.WINDOWS:
        b = period(name,local["periods"][name],books["4H"][name],books["15m"][name],feed,
                   prior["periods"][name],paid["periods"][name]["15m"][SINGLE]["tagged"],fees,rolling)
        result["periods"][name] = b
        a = b["groups"]["all"]
        print(name,len(b["eligible"]),a["trades"],a["win"],round(100*a["max_dd"],2),
              [round(v["end"],2) for v in b["groups"].values()],a["paid"],round(a["bound"]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Add the archived four-hour V3 source to the existing local 15m long account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_plus_four <directory>
No combined scoring, timing adjustment or cross-period feature is used.
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_capacity as mk
from . import chart_pooled as cp
from . import chart_warning as w
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import depth_capital as dc
from . import four_concentration as fc
from . import four_warning as fw
from . import local_calendar as cal
from . import local_longs as ll
from . import local_lower as lp
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc


def load():
    result,_,old,fees,rolling = d.load()
    _,local = lp.load_local("15m",result)
    base = p.archive(cal.INPUT,cal.DIGEST)
    extra = p.archive(fc.WARNING,fc.DIGEST)
    for record in (base,extra):
        assert all(record[k]==result[k] for k in ("versions","costs","risk"))
    result["inputs"].extend([cal.DIGEST,fc.DIGEST])
    result["sources"] = {q.name:o.sha(q) for q in map(Path,[__file__,cp.__file__,c.__file__,
                         d.__file__,cal.__file__,mk.__file__,ll.__file__,lp.__file__,fv.__file__])}
    return result,local["periods"],old["4H"],base["periods"],extra["periods"],fees,rolling


def data_keys(book):
    return {s:tuple(record[k] for k in ("start","bars","ohlc_sha256","digits"))
            for s,record in book["instruments"].items()}


def combine(local,four):
    assert local["window"]==four["window"] and data_keys(local)==data_keys(four)
    left = [t for t in local["tickets"] if t["event"].startswith(cal.ARM+"/")]
    longs = ll.sides(left)
    left = [t for t in left if t["event"] in longs]
    right = w.eligible([t for t in four["tickets"] if t["event"].startswith("V3/")])
    items = left+right
    keys = {cap.key(t) for t in items}
    assert len(keys)==len(items)
    alt = {cap.key(t):t for t in local["alternative"] if t["event"] in longs}
    alt.update({cap.key(t):t for t in four["alternative"] if t["event"].startswith("V3/") and cap.key(t) in keys})
    assert alt.keys()<=keys
    return items,alt,cp.representatives(items)


def capital(name,items,alt,market,grid,ref):
    account = fv.value(items,alt,market,grid)
    paths = {t["event"]:mk.fractions(t,market,grid) for t in items}
    bound = mk.compute(items,paths)
    assert len(paths)==len(items) and account["highest"]<=bound["peak"]+1e-6
    assert account["end"]<=bound["end"]+1e-6
    change = rc.delta(ref,account,{key for key in paths if key.startswith("V3/")})
    sources = cp.breakdown(account)
    assert sources["V3"]["n"]==change["added"] and sources["V3"]["net"]==change["net"]
    return dict(account,bound=bound,change=change,source=sources,attribution=fw.attribution(account,items,grid),
                calendar=cal.split(name,items,market,grid,account))


def period(name,local,four,base,extra,fees,rolling):
    raw,alt,aliases = combine(local,four)
    market,grid = (uc.marks(local,rolling) if name=="recent" else
                   dc.market_for(name,local["instruments"],fees))
    results = {}
    for label,group in cc.groups(raw):
        left = base["15m"][cal.ARM][label]
        right = extra["retest"]["V3"][label]
        for arm,target in ((cal.ARM,left),("V3",right)):
            check = fv.value([t for t in group if t["event"].startswith(arm+"/")],alt,market,grid)
            assert all(check[k]==target[k] for k in check)
        items = [t for t in group if t["event"] not in aliases]
        if label=="matched":
            matched = {t["event"] for t in items}
        if label.startswith("random"):
            assert matched=={t["event"] for t in items}
        rec = capital(name,items,alt,market,grid,left)
        rec.update(local_end=left["end"],four_end=right["end"])
        if label=="all" and aliases:
            full = fv.value(group,alt,market,grid)
            assert full["accepted"]==rec["accepted"]
        results[label] = rec
    return dict(groups=results,duplicates=aliases)


def main(root):
    out = root/"okx26-local-plus-four.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,local,four,base,extra,fees,rolling = load()
    for name in x.WINDOWS:
        entry = period(name,local[name],four[name],base[name],extra[name],fees,rolling)
        result["periods"][name] = entry
        a = entry["groups"]["all"]
        print(name,a["candidates"],a["trades"],a["win"],round(100*a["max_dd"],2),
              [round(v["end"],2) for v in entry["groups"].values()],
              round(a["highest"],2),round(a["bound"]["peak"],2),a["source"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Separate independent equal-count trade diagnostics from funded cash bridges.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_paired_costs <directory>
Never compound overlapping independent receipts. A conditional subset is
anchored to actual admissions, not each control's own occupancy.
"""
from collections import defaultdict
from math import fsum
from pathlib import Path
import sys

from . import capital as c
from . import confirmation_capital as cc
from . import local_plus_four as mix
from . import local_plus_four_vvv as stress
from . import observe as o
from . import peers as p
from . import reclaim as x

FIELDS = ("gross","fees","friction","funding","net")
LABELS = ("matched","random1","random2")


def receipt(t):
    assert len(t["legs"])==2
    values = {k:fsum(l[k] for l in t["legs"])/2 for k in FIELDS}
    assert abs(values["net"]-t["net_r"])<1e-8
    assert abs(values["net"]-values["gross"]+sum(values[k] for k in FIELDS[1:-1]))<1e-5
    return values


def summarize(rows):
    n = len(rows)
    assert n>0
    return dict(n=n,wins=sum(r["net"]>0 for r in rows),
                **{k:fsum(r[k] for r in rows)/n for k in FIELDS})


def difference(values):
    a,b,c2 = (values[k] for k in LABELS)
    return {k:a[k]-.5*(b[k]+c2[k]) for k in FIELDS}


def pairs(groups,selected):
    maps = {k:{t["event"]:t for t in groups[k]} for k in LABELS}
    real = maps["matched"]
    assert selected<=real.keys()
    values = {}
    weeks = defaultdict(list)
    for label,lookup in maps.items():
        assert lookup.keys()==real.keys() and len(lookup)==len(groups[label])
        rows = {}
        for event in sorted(selected):
            t,a = lookup[event],real[event]
            assert all(a[k]==t[k] for k in ("symbol","model","side","score"))
            assert t["end_i"]-t["i"]==a["end_i"]-a["i"]
            rows[event] = receipt(t)
        values[label] = rows
    means = {k:summarize(list(d.values())) for k,d in values.items()}
    for event in sorted(selected):
        a = real[event]
        expiry = a["time"]+(a["end_i"]-a["i"])*o.FIVE
        weeks[str(expiry)].append(difference({k:v[event] for k,v in values.items()}))
    by_week = {k:summarize(v) for k,v in sorted(weeks.items())}
    spread = difference(means)
    for k in FIELDS:
        assert abs(fsum(w[k]*w["n"] for w in by_week.values())/len(selected)-spread[k])<1e-7
    return dict(mean_r=means,spread_r=spread,expiry_groups=by_week)


def actual(groups,prior):
    paid = {}
    for label in LABELS:
        by_id = {t["event"]:receipt(t) for t in groups[label]}
        account = prior[label]
        totals = {k:fsum(by_id[a["event"]][k]*a["risk"] for a in account["accepted"]) for k in FIELDS}
        assert all(abs(totals[k]-account["components"][k])<1e-6 for k in FIELDS)
        paid[label] = dict(totals,n=account["trades"],end=account["end"])
    return dict(cash=paid,spread=difference(paid))


def main(root):
    out = root/"okx26-local-paired-costs.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,local,four,_,_,_,_ = mix.load()
    parent = p.archive(stress.ORIGINAL,stress.SHA)
    assert parent["sources"]==result["sources"] and parent["inputs"]==result["inputs"]
    result["inputs"].append(stress.SHA)
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,stress.__file__])})
    for name in x.WINDOWS:
        book = parent["periods"][name]
        rows,_,aliases = mix.combine(local[name],four[name])
        assert aliases==book["duplicates"]
        groups = dict(cc.groups([t for t in rows if t["event"] not in aliases]))
        prior = book["groups"]
        events = {t["event"] for t in groups["matched"]}
        admitted = {t["event"] for t in prior["matched"]["accepted"]}
        record = dict(all_pairs=pairs(groups,events),real_clock_subset=pairs(groups,admitted),
                      funded=actual(groups,prior))
        result["periods"][name] = record
        for key in ("all_pairs","real_clock_subset"):
            r = record[key]
            print(name,key,[(v["n"],round(v["net"],4)) for v in r["mean_r"].values()],
                  [round(v,5) for v in r["spread_r"].values()],
                  sum(v["net"]>0 for v in r["expiry_groups"].values()),len(r["expiry_groups"]),flush=True)
        print("funded",record["funded"]["spread"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

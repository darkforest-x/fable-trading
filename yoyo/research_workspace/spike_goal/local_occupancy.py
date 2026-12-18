"""Audit historical native admission decisions from open positions and timestamp ties.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_occupancy <directory>
All returns are independent receipt diagnostics. Never trade a skip label.
"""
from collections import defaultdict
from pathlib import Path
import sys

from . import capital as c
from . import confirmation_capital as cc
from . import local_paired_costs as paired
from . import local_plus_four as mix
from . import local_plus_four_vvv as stress
from . import observe as o
from . import peers as p
from . import reclaim as x

INPUT = p.ROOT/"exp-spike-local-paired-costs-okx26-20261219-v1"/"okx26-local-paired-costs.json.gz"
DIGEST = "6876951d59324ef52234ccbbcf090b4e8521b9bab45068c845270f0d5a52e12f"


def decision(t,admitted):
    """Only already funded older entries, closure by i and simultaneous native priority are observable."""
    i = t["i"]
    older = [a for a in admitted if a["i"]<i and not a["last"]<=i]
    ahead = [a for a in admitted if a["i"]==i and (-a["score"],a["event"])<(-t["score"],t["event"])]
    assert len(older)+len(ahead)<=c.SLOTS
    tag = "available"
    if any(a["symbol"]==t["symbol"] for a in older):
        tag = "older_same"
    elif len(older)==c.SLOTS:
        tag = "older_full"
    elif any(a["symbol"]==t["symbol"] for a in ahead):
        tag = "tied_same"
    elif len(older)+len(ahead)==c.SLOTS:
        tag = "tied_full"
    return tag,len(older)


def partitions(items,account):
    index = {t["event"]:t for t in items}
    admitted = [index[a["event"]] for a in account["accepted"]]
    skipped = dict(account["skips"])
    assert len(index)==len(items)==len(admitted)+len(skipped)
    eligible,clock = {},defaultdict(list)
    for t in items:
        k = t["event"]
        tag,used = decision(t,admitted)
        reason = None if tag=="available" else ("busy" if tag.endswith("same") else "capacity")
        assert skipped.get(k)==reason
        eligible[k] = tag
        if not tag.startswith("older"):
            clock[t["i"]].append((k,used))
    for group in clock.values():
        tied = any(eligible[k].startswith("tied") for k,_ in group)
        for k,used in group:
            if eligible[k]=="available":
                eligible[k] = "won_tie" if tied else ("one_open" if used else "flat")
    assert {k for k,v in eligible.items() if v in ("won_tie","flat","one_open")}=={t["event"] for t in admitted}
    return eligible


def report(groups,prior,ref):
    actual = partitions(groups["all"],prior["all"])
    tags = partitions(groups["matched"],prior["matched"])
    buckets = defaultdict(set)
    for key,tag in tags.items():
        buckets[tag].add(key)
    records = {k:paired.pairs(groups,v) for k,v in sorted(buckets.items())}
    for key,cells in (("all_pairs",set(records)),("real_clock_subset",{"won_tie","flat","one_open"})):
        for label in paired.LABELS:
            parts = [v["mean_r"][label] for k,v in records.items() if k in cells]
            base = ref[key]["mean_r"][label]
            assert sum(v["n"] for v in parts)==base["n"]
            assert abs(sum(v["net"]*v["n"] for v in parts)/base["n"]-base["net"])<1e-8
    return dict(all_tags=actual,paired_tags=tags,cells=records,
                changed_on_restriction=sorted(k for k,v in tags.items() if actual[k]!=v))


def main(root):
    out = root/"okx26-local-occupancy.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,local,four,_,_,_,_ = mix.load()
    parent = p.archive(stress.ORIGINAL,stress.SHA)
    ref = p.archive(INPUT,DIGEST)
    assert parent["sources"]==result["sources"] and parent["inputs"]==result["inputs"]
    result["inputs"].extend([stress.SHA,DIGEST])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,paired.__file__])})
    for name in x.WINDOWS:
        book = parent["periods"][name]
        rows,_,aliases = mix.combine(local[name],four[name])
        assert aliases==book["duplicates"]
        groups = dict(cc.groups([t for t in rows if t["event"] not in aliases]))
        rec = report(groups,book["groups"],ref["periods"][name])
        result["periods"][name] = rec
        print(name,len(rec["changed_on_restriction"]),flush=True)
        for k,v in rec["cells"].items():
            print(k,v["mean_r"]["matched"]["n"],[round(s["net"],4) for s in v["mean_r"].values()],
                  len(v["expiry_groups"]),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Bound the need to recover orders originally blocked by two different coins.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_blocked_budget <directory>
The pre-batch set includes only original positions alive after current exits.
Never use the classification for admission. All results are aggregate counts.
"""
from collections import Counter
from itertools import groupby
from pathlib import Path
import sys

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_relative_fade as previous
from . import mac_winner_budget as bound
from . import observe as o
from . import peers as p

CATEGORIES = ("funded","same_coin","full","simultaneous")


def partition(items,account):
    """Attribute a skip to the state before the batch if priority alone could not help."""
    paid = {v["event"] for v in account["accepted"]}
    skipped = dict(account["skips"])
    assert not paid.intersection(skipped) and len(paid)+len(skipped)==len(items)
    held,groups = {},{}
    for at,batch in groupby(sorted(items,key=lambda x:(x["i"],-x["score"],x["event"])),key=lambda x:x["i"]):
        prior = {s:z for s,z in held.items() if z>at}
        held = dict(prior)
        for t in batch:
            k,s = t["event"],t["symbol"]
            assert k not in groups and t["last"]>at
            if k in paid:
                assert s not in held and len(held)<c.SLOTS
                held[s] = t["last"]
                groups[k] = "funded"
            else:
                assert skipped[k]==("busy" if s in held else "capacity")
                assert s in held or len(held)==c.SLOTS
                groups[k] = "same_coin" if s in prior else "full" if len(prior)==c.SLOTS else "simultaneous"
    return groups


def diagnostic(items,paths,account,old):
    groups = partition(items,account)
    assert all(account[k]==v for k,v in old["original"].items())
    rows,bonus,max_factor = bound.credits(items,paths)
    assert max_factor==old["admission_factor"] and len(rows)==old["winners"]
    wins = Counter(groups[k] for _,_,_,k,_ in rows)
    counts = Counter(groups.values())
    assert wins["funded"]==account["win"]
    free = {k for k,kind in groups.items() if kind!="full"}
    all_wins,full = bound.curves(rows,free)
    assert np.array_equal(all_wins,old["counts"]["all"]["log_upper"])
    old_line = old["counts"]["missed"]["log_upper"]
    assert (full>=np.asarray(old_line)-1.e-9).all()
    terminal = bound.threshold(full,0.)
    peak = bound.threshold(full,bonus)
    for mode,value in (("terminal",terminal),("peak",peak)):
        prior = old["counts"]["missed"][mode]
        if prior["minimum"] is not None:
            assert value["minimum"] is not None and value["minimum"]<=prior["minimum"]
    groups_count = {k:dict(n=counts[k],win=wins[k]) for k in CATEGORIES}
    return dict(groups=groups_count,terminal=terminal,peak=peak,full_log_upper=full.tolist(),
                original=old["original"],all_missed_min=old["counts"]["missed"]["terminal"]["minimum"])


def main(root):
    out = root/"okx26-mac-blocked-budget.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,_ = bound.m.restore(bound.pool.LEDGER)
    baseline = p.archive(previous.BUDGET,previous.DIGEST)
    assert baseline["hindsight_only"] and baseline["target"]==bound.TARGET
    assert all(baseline[k]==result[k] for k in ("inputs","versions","risk","costs"))
    assert baseline["sources"]["mac_winner_budget.py"]==o.sha(Path(bound.__file__))
    result.update(hindsight_only=True,target=bound.TARGET,round_up=bound.ROUND_UP,windows=chain.WINDOWS)
    result["inputs"].append(previous.DIGEST)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,bound.__file__,previous.__file__,
        bound.m.__file__,bound.pool.__file__,c.__file__,chain.__file__,chain.mk.__file__,chain.cc.__file__])})
    for name in chain.WINDOWS:
        book,ref,market,grid = start(name)
        record = {}
        for label,items in chain.cc.groups(book["tickets"]):
            paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in items}
            record[label] = diagnostic(items,paths,ref[label],baseline["periods"][name][label])
        result["periods"][name] = record
        print(name,record["all"]["groups"],[(r["peak"]["minimum"],r["terminal"]["minimum"],
                    round(r["peak"]["zero_ceiling"],2)) for r in record.values()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

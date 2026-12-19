"""Replay V4.2 first and V3 second using the verified two-way Mac observer.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v4_before_v3 <directory>
Keep original daily portfolio contracts, including its V4.2 entries. Only
remove supplemental V4.2 followers before the independent seat replays.
"""
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_version_follow as both
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-version-follow-okx26-20261219-v1"/"okx26-mac-version-follow.json.gz"
SHA = "3842c1b6dd6479c0fdcc460283cd653d76d1dcb2301673e368ddf914559cf5fb"
ext,policy = both.extension,both.policy


def forward(items,proof,grid):
    """At signal time the decision depends on version order and the live quote only."""
    keep = both.selected(items,proof,grid)
    result = {}
    for k,v in keep.items():
        first = v["source"]
        assert first and both.versions.family(k)!=both.versions.family(first)
        assert proof[first]["signal"]+o.FIVE<v["signal"] and proof[first]["side"]==v["side"]
        if both.versions.family(k)=="V3":
            result[k] = v
    return result


def compare(name,inputs,daily,gates,prior,reference,exe):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    chain.check_book(base,daily["accounts"],market,grid)
    assert not reference["changed"] and not reference["aliases"]
    proof = reference["decisions"]
    assert both.selected(broad["tickets"],proof,grid)==reference["proof"]
    join = ext.scope.scoped(ext.join,PREFIX=both.PREFIX)
    full,eligible = join(base,broad,reference["added"],prior["proof"],gates["full"]["proof"])
    assert eligible==set(reference["eligible"])
    alt = {chain.cap.key(t):t for t in full["alternative"]}
    for k,items in chain.cc.groups(full["tickets"]):
        # JSON converts NumPy net values to Python floats. Rebuild and compare
        # every field first to keep the original scalar type during attribution.
        stored = reference["shadow"][k]
        current = chain.fv.value(items,alt,market,grid)
        assert all(stored[key]==v for key,v in current.items())
        original = policy.finance(items,eligible,dict(stored,**current),alt,market,grid,exe)
        assert all(reference["accounts"][k][key]==v for key,v in original.items())
    evaluate = ext.scope.scoped(ext.evaluate,PREFIX=both.PREFIX,join=join,confirmations=forward)
    result = evaluate(name,inputs,daily,gates,proof,exe,prior)
    extra = set(reference["added"])
    removed = {k for k in extra if both.versions.family(k)=="V4.2"}
    assert set(result["added"])==extra-removed and set(result["eligible"])==eligible-removed
    assert not result["aliases"]
    for k,a in result["accounts"].items():
        old = reference["accounts"][k]
        assert a["eligible_bound"]["peak"]<=old["eligible_bound"]["peak"]+1.e-5
        a["vs_both"] = chain.effect(old,a,set())
        a["vs_both_end"] = old["end"]
        a["vs_both_dd"] = old["max_dd"]
    return result


def main(root):
    out = root/"okx26-mac-v4-before-v3.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = both.watch.prior.baseline()
    reference = p.archive(SOURCE,SHA)
    prior = p.archive(both.history.SOURCE,both.history.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    gates = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    for doc in (prior,daily,gates,reference):
        assert all(doc[k]==result[k] for k in ("risk","versions","costs"))
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
    assert {both.history.SHA,policy.weeks.SHA,policy.shadow.SHA}<=set(reference["inputs"])
    sources = [both.__file__,both.versions.__file__,both.same.RULE,both.same.votes.RULE,ext.__file__,
               ext.scope.__file__,ext.mid.__file__,policy.__file__,policy.weeks.__file__,policy.shadow.__file__,
               policy.shadow.seat.RULE,both.watch.__file__,chain.__file__,chain.mk.__file__,c.__file__]
    for f in map(Path,sources):
        assert reference["sources"][f.name]==o.sha(f)
    result["inputs"].extend([SHA,both.history.SHA,policy.weeks.SHA,policy.shadow.SHA])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,*sources])})
    with tempfile.TemporaryDirectory() as folder:
        exe = policy.shadow.seat.build(Path(folder))
        for name in chain.WINDOWS:
            row = compare(name,start(name),daily["periods"][name],gates["periods"][name],
                          prior["periods"][name],reference["periods"][name],exe)
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name,len(row["proof"]),len(row["added"]),a["trades"],round(a["end"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Add same-symbol cross-version follow-through to the daily Mac payer book.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_version_follow <directory>
Route each decision only to prior quotes of the other version. The two Swift
observers do not see eligibility, cash allocations, or future release times.
Reapply the original control clocks and the frozen reservation policy.
"""
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_same_coin as same
from . import mac_version_access as versions
from . import mac_watch_four as extension
from . import mac_watch_payer as policy
from . import observe as o
from . import peers as p

PREFIX = "OtherVersion/"
history,watch = extension.history,extension.watch


def route(rows):
    """A query and its own quote must go to different observers, even across V4 modes."""
    streams = {v:[] for v in versions.FAMILIES}
    for r in rows:
        tag = versions.family(r["event"])
        assert r["kind"] in (0,1,2)
        for v,stream in streams.items():
            if (tag==v)==(r["kind"]==1):
                stream.append(r)
    return streams


def replay(items,grid,exe,clip):
    rows = same.votes.messages(items,grid)
    result = {}
    for version,events in route(rows).items():
        answers = same.replay(events,exe)
        if clip:
            cut = grid[len(grid)//2]
            partial = same.replay([r for r in events if r["time"]<=cut],exe)
            assert partial=={k:v for k,v in answers.items() if v["signal"]<=cut}
        assert all(versions.family(k)==version for k in answers)
        assert not result.keys() & answers.keys()
        result.update(answers)
    actual = {t["event"]:t for t in items}
    assert actual.keys()==result.keys()
    for k,v in result.items():
        t = actual[k]
        assert v["signal"]==t["time"]-o.FIVE and t["side"]==v["side"]
        if v["source"]:
            source = actual[v["source"]]
            assert versions.family(v["source"])!=versions.family(k)
            assert t["symbol"]==source["symbol"] and source["time"]<v["signal"]<grid[source["last"]]
            assert v["keep"]==(source["side"]==t["side"])
        else:
            assert not v["keep"]
    return result


def observe(book,grid,exe):
    items = [t for t in book["tickets"] if not t["draw"]]
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    proof = replay(items,grid,exe,True)
    other = replay(chain.cap.downside(items,alt),grid,exe,False)
    # The archived adverse replay inside finance is valid only if the eligible sources persist.
    assert {k for k,v in proof.items() if v["keep"]}=={k for k,v in other.items() if v["keep"]}
    return proof,sorted(k for k in proof if proof[k]!=other[k])


def selected(items,proof,grid):
    assert proof.keys()=={t["event"] for t in items if not t["draw"]}
    return {k:v for k,v in proof.items() if v["keep"]}


def direction(added,account):
    """Classify only newly funded proposals, by the version entering second."""
    extra = [t for t in account["accepted"] if t["event"] in added]
    result = {}
    for version in versions.FAMILIES:
        group = [t for t in extra if versions.family(t["event"])==version]
        result[version] = dict(n=len(group),win=sum(t["net"]>0 for t in group),net=sum(t["net"] for t in group))
    assert sum(t["n"] for t in result.values())==account["extension"]["added"]
    assert abs(sum(t["net"] for t in result.values())-account["extension"]["net"])<1.e-6
    return result


def main(root):
    out = root/"okx26-mac-version-follow.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = watch.prior.baseline()
    prior = p.archive(history.SOURCE,history.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    gates = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    shadow = p.archive(policy.SOURCE,policy.SHA)
    for doc in (prior,daily,gates,shadow):
        assert all(doc[k]==result[k] for k in ("risk","versions","costs"))
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
    assert {policy.weeks.SHA,policy.shadow.SHA,policy.SHA}<=set(prior["inputs"])
    for f in map(Path,[policy.__file__,watch.__file__,policy.shadow.__file__,policy.shadow.seat.RULE,
                       policy.weeks.__file__]):
        assert prior["sources"][f.name]==o.sha(f)
    result["inputs"].extend([history.SHA,policy.weeks.SHA,policy.shadow.SHA,policy.SHA])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,policy.__file__,watch.__file__,
        policy.shadow.__file__,policy.weeks.__file__,policy.shadow.seat.RULE,history.__file__,same.__file__,
        same.RULE,same.votes.RULE,same.votes.__file__,same.votes.prior.__file__,versions.__file__,
        extension.__file__,extension.scope.__file__,extension.mid.__file__,chain.__file__,chain.mk.__file__,c.__file__])})
    lookup = watch.calendar(daily["daily"]["watch"])
    join = extension.scope.scoped(extension.join,PREFIX=PREFIX)
    evaluate = extension.scope.scoped(extension.evaluate,PREFIX=PREFIX,join=join,confirmations=selected)
    with tempfile.TemporaryDirectory() as folder:
        observer = same.build(Path(folder))
        exe = policy.shadow.seat.build(Path(folder))
        for name in chain.WINDOWS:
            inputs = start(name)
            left,source = daily["periods"][name],gates["periods"][name]
            original = policy.evaluate(inputs,left,source,shadow["periods"][name]["core"],lookup,exe)
            assert original==prior["periods"][name]
            answers,changed = observe(inputs[2],inputs[4],observer)
            row = evaluate(name,inputs,left,source,answers,exe,original)
            row.update(decisions=answers,changed=changed)
            for a in row["accounts"].values():
                a["followers"] = direction(set(row["added"]),a)
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name,len(row["proof"]),len(row["added"]),a["trades"],round(a["end"],2),
                  round(a["eligible_bound"]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

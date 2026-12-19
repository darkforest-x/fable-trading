"""Apply the prior-payer eligibility gate after the daily recovery shadow admits.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_watch_payer <directory>
Only use confirmed funding labels from the original signal time. Each matched
calendar independently replays the full unfiltered book, including on stress.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_payer_shadow as shadow
from . import mac_watch_weeks as weeks
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-payer-shadow-okx26-20261219-v1"/"okx26-mac-payer-shadow.json.gz"
SHA = "1f90da7ea032bf3657d3d62caf32c5dabc3614036ca5a432d8cbe289ec50571a"


def combine(core,full,extra):
    """Transfer only namespaced additions. Event time and side are rechecked in labels."""
    proof = dict(core)
    for k in extra:
        assert k.startswith(weeks.watch.PREFIX) and k not in proof
        proof[k] = full[k[len(weeks.watch.PREFIX):]]
    return proof


def finance(items,eligible,ref,alt,market,grid,exe):
    admitted,chosen = shadow.reserve(items,eligible,grid,exe)
    assert admitted=={t["event"] for t in ref["accepted"]}
    value = chain.fv.value(chosen,alt,market,grid)
    assert not value["skips"] and {a["event"] for a in value["accepted"]}==eligible & admitted
    omitted = {v["event"] for v in items}-eligible
    impact = shadow.payer.omit.compare(ref,value,omitted)
    assert not impact["indirect"] and abs(impact["other_lost"])<1.e-6
    paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in chosen}
    bound = chain.mk.compute(chosen,paths)
    assert value["highest"]<=bound["peak"]+1.e-5 and value["end"]<=bound["end"]+1.e-5
    assert bound["peak"]<=ref["bound"]["peak"]+1.e-5
    adverse = chain.cap.downside(items,alt)
    if any(a is not b for a,b in zip(adverse,items)):
        lower,picks = shadow.reserve(adverse,eligible,grid,exe)
        stress = c.allocate(picks,market,grid)
        assert not stress["skips"]
        stress = {k:stress[k] for k in ("end","max_dd","trades")}
    else:
        lower,stress = admitted,value["stress"]
    return dict(value,virtual=sorted(admitted-eligible),total=len(items),impact=impact,bound=bound,
                baseline=ref["end"],baseline_dd=ref["max_dd"],shadow_changed=sorted(lower^admitted),
                stress_with_reservation=stress)


def evaluate(inputs,watch,gates,old,lookup,exe):
    base,ref,broad,market,grid = inputs
    assert weeks.watch.qualify(broad["tickets"],lookup,grid)==watch["proof"]
    original = shadow.evaluate(base,ref,gates["core"],market,grid,exe)
    assert original==old
    book = weeks.recover(base,broad,watch["added"])
    chain.check_book(book,watch["accounts"],market,grid)
    proof = combine(gates["core"]["proof"],gates["full"]["proof"],watch["added"])
    eligible = shadow.labels(book,proof)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    accounts = {}
    for label,items in chain.cc.groups(book["tickets"]):
        funded = finance(items,eligible,watch["accounts"][label],alt,market,grid,exe)
        prior = original["accounts"][label]
        change = chain.effect(prior,funded,set(watch["added"]))
        accounts[label] = dict(funded,prior_shadow=prior["end"],daily_effect=change)
    return dict(accounts=accounts,proof=proof,eligible=sorted(eligible))


def main(root):
    out = root/"okx26-mac-watch-payer.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = weeks.watch.prior.baseline()
    gates = p.archive(shadow.SOURCE,shadow.SHA)
    watch = p.archive(weeks.SOURCE,weeks.SHA)
    old = p.archive(SOURCE,SHA)
    assert old["sources"]["mac_payer_shadow.py"]==o.sha(Path(shadow.__file__))
    assert old["sources"][shadow.seat.RULE.name]==o.sha(shadow.seat.RULE)
    assert watch["sources"]["mac_daily_watch.py"]==o.sha(Path(weeks.watch.__file__))
    assert shadow.SHA in old["inputs"] and weeks.watch.native.DIGEST in watch["inputs"]
    for rec in (gates,watch,old):
        assert all(result[k]==rec[k] for k in ("versions","risk","costs"))
        assert {k:tuple(v) for k,v in rec["windows"].items()}==chain.WINDOWS
    result["inputs"].extend([shadow.SHA,weeks.SHA,SHA])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,shadow.__file__,weeks.__file__,
        weeks.watch.__file__,shadow.seat.__file__,shadow.seat.RULE,shadow.payer.omit.__file__,c.__file__])})
    result["swift_version"] = subprocess.check_output(["swiftc","--version"],text=True)
    lookup = weeks.watch.calendar(watch["daily"]["watch"])
    with tempfile.TemporaryDirectory() as tmp:
        exe = shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            data = evaluate(start(name),watch["periods"][name],gates["periods"][name],
                            old["periods"][name]["core"],lookup,exe)
            result["periods"][name] = data
            a = data["accounts"]["all"]
            print(name,a["trades"],round(a["end"],2),round(a["max_dd"]*100,2),flush=True)
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Compare H12 and D1 recovery clocks under the same payer and shadow rules.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_twelve_watch_capital <directory> <capture SHA>
Reuse the exact V3 plans and native execution receipts. The original D1
portfolio is reconciled independently before testing each H12 replacement.
"""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

from . import after_m1 as chain
from . import capital as c
from . import mac_half_follow as scope
from . import mac_preserve_watch as history
from . import mac_twelve_watch as signal
from . import mac_watch_payer as policy
from . import observe as o
from . import peers as p

PREFIX = "H12Watch/"
clock = SimpleNamespace(DAY=signal.STEP)
calendar = scope.scoped(signal.watch.calendar,p=clock)
qualify = scope.scoped(signal.watch.qualify,p=clock)
recover = scope.scoped(policy.weeks.recover,watch=SimpleNamespace(PREFIX=PREFIX))


def evaluate(name,inputs,lookup,gates,exe,old):
    base,_,broad,market,grid = inputs
    proof = qualify(broad["tickets"],lookup,grid)
    midday = signal.watch.prior.seat.mid.extension(name,inputs,broad,set(proof),PREFIX)
    book = recover(base,broad,midday["added"])
    chain.check_book(book,midday["accounts"],market,grid)
    funding = dict(gates["core"]["proof"])
    for k in midday["added"]:
        assert k.startswith(PREFIX) and k not in funding
        funding[k] = gates["full"]["proof"][k[len(PREFIX):]]
    eligible = policy.shadow.labels(book,funding)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    accounts = {}
    for label,items in chain.cc.groups(book["tickets"]):
        funded = policy.finance(items,eligible,midday["accounts"][label],alt,market,grid,exe)
        # Compare the same source contract under either clock with a shared display key.
        names = [t["event"] for t in items]
        original = old["accounts"][label]
        prior = dict(original,accepted=[dict(t,event=t["event"].replace(signal.watch.PREFIX,PREFIX,1))
                                       for t in original["accepted"]])
        change = chain.effect(prior,funded,set())
        assert len(names)==len(set(names))
        accounts[label] = dict(funded,comparison=change,daily=original["end"],daily_dd=original["max_dd"])
    return dict(accounts=accounts,watch=proof,eligible=sorted(eligible),added=midday["added"],
                copies=midday["copies"],aliases=midday["aliases"],shadow=midday["accounts"])


def main(root,digest):
    out = root/"okx26-mac-twelve-watch-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    raw = p.archive(root/"okx26-mac-twelve-watch.json.gz",digest)
    prior = p.archive(history.SOURCE,history.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    gates = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    shadow = p.archive(policy.SOURCE,policy.SHA)
    result,start = signal.watch.prior.baseline()
    assert raw["period"]=="12H" and raw["sources"]["mac_twelve_watch.py"]==o.sha(Path(signal.__file__))
    assert raw["sources"]["mac_daily_watch.py"]==o.sha(Path(signal.watch.__file__))
    assert raw["engines"]==signal.radar.ENGINES and raw["inputs"]==[signal.watch.native.DIGEST]
    assert {k:tuple(v) for k,v in raw["windows"].items()}==chain.WINDOWS
    for doc in (prior,daily,gates,shadow):
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
        assert all(doc[k]==result[k] for k in ("risk","versions","costs"))
    for f in map(Path,[policy.__file__,policy.shadow.__file__,policy.shadow.seat.RULE,policy.weeks.__file__]):
        assert prior["sources"][f.name]==o.sha(f)
    result["inputs"].extend([digest,history.SHA,policy.weeks.SHA,policy.shadow.SHA,policy.SHA])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,signal.__file__,scope.__file__,
        policy.__file__,signal.watch.__file__,policy.shadow.__file__,policy.weeks.__file__,policy.shadow.seat.RULE,
        history.__file__,chain.__file__,c.__file__])})
    result.update(period="12H")
    lookup = calendar({v["symbol"]:v["visible"] for v in raw["packets"]})
    old = signal.watch.calendar(daily["daily"]["watch"])
    with tempfile.TemporaryDirectory() as folder:
        exe = policy.shadow.seat.build(Path(folder))
        for name in chain.WINDOWS:
            inputs = start(name)
            checks = policy.evaluate(inputs,daily["periods"][name],gates["periods"][name],
                                     shadow["periods"][name]["core"],old,exe)
            assert checks==prior["periods"][name]
            value = evaluate(name,inputs,lookup,gates["periods"][name],exe,checks)
            value["shared"] = sorted(value["watch"].keys() & daily["periods"][name]["proof"].keys())
            result["periods"][name] = value
            a = value["accounts"]["all"]
            print(name,len(value["watch"]),len(value["shared"]),a["trades"],round(a["end"],2),flush=True)
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

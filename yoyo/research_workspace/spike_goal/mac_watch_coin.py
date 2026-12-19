"""One-coin dependence with a chronological choice frozen before the next half.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_watch_coin <directory>
The causal omission uses only prior original paid receipts. A diagnostic
deletes each candidate symbol in isolation, never feeding ranks to selection.
Market observers remain available even when their orders are withdrawn.
"""
from collections import defaultdict
from math import fsum
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_middle_omit_coin as omit
from . import mac_watch_midpoint as source
from . import observe as o
from . import peers as p

policy,early = source.policy,source.early


def contributions(record):
    values = defaultdict(list)
    for r in record["accounts"]["all"]["accepted"]:
        values[record["proof"][r["event"]]["symbol"]].append(r["net"])
    net = {k:fsum(v) for k,v in values.items()}
    assert abs(c.CAPITAL+fsum(net.values())-record["accounts"]["all"]["end"])<1.e-6
    return net


def pick(start,closed):
    """Rank only prior fixed halves by expiry. Never inspect current membership."""
    choices = [(end,k,v) for k,(end,v) in closed.items() if k!="recent" and end<=start]
    if not choices:
        return None
    end,name,net = max(choices)
    coin = min(net,key=lambda k:(net[k],k))
    return dict(previous=name,closed=end,symbol=coin,prior_net=net[coin])


def reserve(items,eligible,alt,market,grid,exe):
    """Rebuild slots including unfunded quotes, independently on the adverse tape."""
    admitted,chosen = policy.shadow.reserve(items,eligible,grid,exe)
    actual = chain.fv.value(chosen,alt,market,grid)
    assert not actual["skips"] and admitted&eligible=={v["event"] for v in actual["accepted"]}
    adverse = chain.cap.downside(items,alt)
    if any(a is not b for a,b in zip(adverse,items)):
        _,picks = policy.shadow.reserve(adverse,eligible,grid,exe)
        down = c.allocate(picks,market,grid)
        assert not down["skips"]
        stress = {k:down[k] for k in ("end","max_dd","trades")}
    else:
        stress = actual["stress"]
    return dict(actual,virtual=sorted(admitted-eligible),stress_with_reservation=stress)


def summary(value):
    return {k:value[k] for k in ("end","trades","win","max_dd","highest","components",
                                  "ambiguous","stress_with_reservation")}


def decompose(before,after,remove):
    """Even an unfunded virtual order can displace a paid one."""
    impact = chain.effect(before,after,set())
    assert all(v["event"] not in remove for v in after["accepted"])
    direct = [v for v in before["accepted"] if v["event"] in remove]
    net = fsum(v["net"] for v in direct)
    assert abs(impact["delta"]+impact["lost"]-impact["freed"]-impact["resized"])<1.e-6
    return dict(omitted_net=net,omitted_fills=len(direct),other_lost=impact["lost"]-net,
                virtual=len(remove.intersection(before["virtual"])),**impact)


def evaluate(name,book,market,grid,ref,exe,choice):
    if choice:
        assert choice["closed"]<=source.WINDOWS[name][0]<min(v["signal"] for v in ref["proof"].values())
    eligible = policy.shadow.labels(book,ref["proof"])
    assert sorted(eligible)==ref["eligible"]
    by_coin = omit.partition(book["tickets"])
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    groups = dict(chain.cc.groups(book["tickets"]))
    early.paired(groups)
    before = {}
    for k,items in groups.items():
        a = reserve(items,eligible,alt,market,grid,exe)
        for field in ("end","max_dd","components","accepted","virtual","stress_with_reservation"):
            assert a[field]==ref["accounts"][k][field]
        before[k] = a
    net = contributions(ref)
    cases = {}
    for s,remove in sorted(by_coin.items()):
        pool = source.pc.subset(book,ref["proof"].keys()-remove)
        subset = dict(chain.cc.groups(pool["tickets"]))
        early.paired(subset)
        accounts = {}
        for k,items in subset.items():
            assert all(t["symbol"]!=s for t in items)
            a = reserve(items,eligible-remove,alt,market,grid,exe)
            effect = decompose(before[k],a,remove)
            if k=="all":
                assert abs(effect["omitted_net"]-net.get(s,0.))<1.e-6
            accounts[k] = dict(summary(a),effect=effect)
        cases[s] = accounts
    stats = {k:omit.stats({s:v[k]["end"] for s,v in cases.items()}) for k in before}
    base = {k:summary(a) for k,a in before.items()}
    # A missing or inactive prior loser is not replaced by a current-period asset.
    causal = cases.get(choice["symbol"],base) if choice else base
    print(name,choice,stats["all"],[round(v["end"],2) for v in causal.values()],flush=True)
    return dict(base=base,contributions=net,choice=choice,chronological=causal,stress=stats,cases=cases)


def main(root):
    out = root/"okx26-mac-watch-coin.json.gz"
    if out.exists():
        raise FileExistsError(out)
    engine,(book,market,grid,ref,_) = source.earlier()
    result,start = policy.weeks.watch.prior.baseline()
    original = p.archive(source.desk.history.SOURCE,source.desk.history.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    for doc in (engine,original,daily):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    name = early.rec.NAME
    with tempfile.TemporaryDirectory() as tmp:
        exe = policy.shadow.seat.build(Path(tmp))
        periods = {name:evaluate(name,book,market,grid,ref,exe,None)}
        closed = {name:(source.WINDOWS[name][1],periods[name]["contributions"])}
        for name,(begin,end) in chain.WINDOWS.items():
            choice = pick(begin,closed)
            assert choice
            base,_,broad,market,grid = start(name)
            book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
            periods[name] = evaluate(name,book,market,grid,original["periods"][name],exe,choice)
            closed[name] = end,periods[name]["contributions"]
    assert periods["recent"]["choice"]==periods["primary"]["choice"]
    result.update(windows=source.WINDOWS,periods=periods)
    result["inputs"].extend([early.SHA,early.VERIFIED,source.audit.CONTEXT,source.desk.history.SHA,policy.weeks.SHA])
    files = [__file__,source.__file__,omit.__file__,early.__file__,policy.__file__,policy.weeks.__file__,
             policy.shadow.__file__,policy.shadow.seat.__file__,policy.shadow.seat.RULE,chain.__file__,
             chain.fv.__file__,chain.cap.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

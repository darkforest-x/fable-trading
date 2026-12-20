"""Monetize existing receiving-side V3 longs only in a prior same-coin D1 watch.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_daily_receiver <directory>
No new offers, changed rankings or moved slots. The published settlement must
precede confirmation and an observation coincident with the signal cannot
initiate the watch. Reuse frozen native legs on each separate control clock.
"""
from math import isfinite
from pathlib import Path
import sys
import tempfile

from . import mac_failed_anchor as rule

policy,frozen = rule.policy,rule.frozen
chain,c,o,p = rule.chain,rule.c,rule.o,rule.p
watch = policy.weeks.watch


def exceptions(watches,proof,decisions):
    """Use published funding before signal time, excluding missing or zero values."""
    assert decisions.keys()==proof.keys() and watches.keys()<=proof.keys()
    extra = set()
    for k,w in watches.items():
        t = proof[k]
        assert w["symbol"]==t["symbol"] and w["signal"]==t["signal"] and t["side"]==1
        assert w["modes"] and w["day"]<=t["signal"]<w["day"]+p.DAY
        assert "V3" in k.split("/")
        if t["rate"] is None:
            assert t["settlement"]==0 and not t["keep"]
            continue
        assert 0<t["settlement"]<t["signal"] and isfinite(t["rate"])
        assert t["keep"]==(t["rate"]>0)
        if decisions[k]["allowed"] and t["rate"]<0:
            extra.add(k)
    return extra


def unchanged(before,after,extra):
    prior = {r["event"] for r in before["accepted"]}
    now = {r["event"] for r in after["accepted"]}
    added = set(before["virtual"])&extra
    assert not prior&extra and now==prior|added
    assert set(after["virtual"])==set(before["virtual"])-added
    return added


def evaluate(inputs,daily,ref,lookup,closed,known,obs,seat):
    raw,_,broad,market,grid = inputs
    assert watch.qualify(broad["tickets"],lookup,grid)==daily["proof"]
    core = policy.weeks.recover(raw,broad,daily["added"])
    decisions,before,groups,paid = rule.replay(core,ref["proof"],closed,market,grid,obs,seat)
    for k,account in before.items():
        assert rule.prior.summary(account)==known[k]["baseline"]
        assert len(account["virtual"])==known[k]["virtual"]
    # Include existing V3 representatives also when the daily source was a duplicate.
    watches = watch.qualify(core["tickets"],lookup,grid)
    for k in daily["added"]:
        assert k.startswith(watch.PREFIX) and watches[k]==daily["proof"][k.removeprefix(watch.PREFIX)]
    cut = int(grid[len(grid)//2])
    prefix = watch.qualify([t for t in core["tickets"] if t["time"]-o.FIVE<=cut],
                           {k:v for k,v in lookup.items() if k[1]<=cut},grid)
    assert prefix=={k:w for k,w in watches.items() if w["signal"]<=cut}
    extra = exceptions(watches,ref["proof"],decisions)
    assert not paid&extra
    eligible = paid|extra
    rule.source.early.paired({k:[t for t in ts if t["event"] in eligible] for k,ts in groups.items()})
    alt = {chain.cap.key(t):t for t in core["alternative"]}
    result = {}
    for k,items in groups.items():
        initial = before[k]
        value = rule.prior.reserve(items,eligible,alt,market,grid,seat)
        added = unchanged(initial,value,extra)
        rows = chain.cap.downside(items,alt)
        a,prev = policy.shadow.reserve(rows,paid,grid,seat)
        b,now = policy.shadow.reserve(rows,eligible,grid,seat)
        assert a==b and {r["event"] for r in now}=={r["event"] for r in prev}|(a&extra)
        effect = chain.effect(initial,value,extra)
        assert not effect["indirect"] and not effect["displaced"] and effect["added"]==len(added)
        result[k] = dict(rule.prior.summary(value),baseline=rule.prior.summary(initial),
                         effect=effect,accepted=value["accepted"],virtual=value["virtual"],
                         candidates=len(items),upper=rule.capacity(items,eligible,value,market,grid))
    eth = {}
    if rule.archive.ETH in decisions:
        eth = dict(before=rule.archive.eth_case(ref,before["all"]),after=rule.archive.eth_case(ref,result["all"]),
                   exception=rule.archive.ETH in extra)
    return dict(accounts=result,eth=eth,qualified=watches,extra=sorted(extra),prior=len(paid),
                sources=len(decisions),prefix=len(prefix),distinct_days=len({(v["symbol"],v["day"])
                    for v in watches.values()}))


def main(root):
    out = root/"okx26-mac-daily-receiver.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = policy.weeks.watch.prior.baseline()
    old = p.archive(rule.archive.SOURCE,rule.archive.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    for doc in (old,fixed,daily,base):
        assert all(result[k]==doc[k] for k in ("versions","costs","risk"))
    for path in map(Path,[rule.clock.RULE,rule.prior.__file__,policy.shadow.seat.RULE,c.__file__]):
        assert old["sources"][path.name]==o.sha(path)
    assert daily["sources"][Path(watch.__file__).name]==o.sha(Path(watch.__file__))
    lookup = watch.calendar(daily["daily"]["watch"])
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    result.update(windows=chain.WINDOWS,inputs=[*old["inputs"],rule.archive.SHA],sources=dict(old["sources"]))
    files = [__file__,rule.__file__,watch.__file__,chain.cap.__file__,chain.mk.__file__,chain.fv.__file__,
             rule.prior.__file__,policy.weeks.__file__,policy.shadow.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        obs,seat = rule.clock.build(Path(tmp)),policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],lookup,closed,
                           old["periods"][name],obs,seat)
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name,len(row["extra"]),a["effect"]["added"],round(a["end"],2),
                  round(a["max_dd"]*100,2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

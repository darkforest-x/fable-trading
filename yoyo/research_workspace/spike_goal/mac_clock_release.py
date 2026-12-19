"""Treat non-paying calendar opportunities as absent before Swift reservation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_clock_release <directory>
Keep the separate published ranking book and all economic terms unchanged.
Native chronological choices are frozen before any optional-spare diagnostic.
"""
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_clock_spares as frozen
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-clock-spares-okx26-20261219-v1"/"okx26-mac-clock-spares.json.gz"
SHA = "0a032659e17d9f56745f2b0ad98858f04f0c4922b7e871f580aa62e192e65891"
prior,clock,policy = frozen.pins.prior,frozen.clock,frozen.policy
ETH = policy.weeks.watch.PREFIX+"Weekly/V3/ETH-USDT-SWAP/2026-12-14/M2-A/1797467400"


def eth_case(ref,account):
    """Check the daily relay's source identity, not the broad pool's display ID."""
    assert ref["proof"][ETH]["signal"]==1797469500000
    return next((v for v in account["accepted"] if v["event"]==ETH),None)


def refilled(items,eligible,alt,market,grid,seat):
    """Funding belongs to the original signal. The matched clocks inherit that eligibility."""
    pool = [t for t in items if t["event"] in eligible]
    record = prior.reserve(pool,eligible,alt,market,grid,seat)
    assert not record["virtual"]
    independent = chain.fv.value(pool,alt,market,grid)
    for field in ("accepted","end","components","max_dd","highest"):
        assert record[field]==independent[field]
    assert independent["stress"]==record["stress_with_reservation"]
    return record


def migration(a,b):
    """Separate admissions from foregone PnL and resizing of trades retained under both rules."""
    assert not b["virtual"]
    delta = chain.effect(a,b,set())
    new = set(delta["indirect"])
    old = set(delta["displaced"])
    assert not new.intersection(a["virtual"])
    assert a["trades"]+len(new)-len(old)==b["trades"]
    def change(rows,ids):
        return [v for v in rows["accepted"] if v["event"] in ids]
    admitted = change(b,new)
    lost = change(a,old)
    assert len(admitted)==len(new) and len(lost)==len(old)
    return dict(delta=delta["delta"],admitted=admitted,displaced=lost,resized=delta["resized"],
                net_added=delta["freed"],net_displaced=delta["lost"])


def chronological(book,ref,closed,timing,archived,market,grid,observer,seat):
    payer = policy.shadow.labels(book,ref["proof"])
    decisions = clock.select(ref["proof"],closed,observer)
    if timing:
        assert decisions==timing["proof"]
    allowed = {k for k,v in decisions.items() if v["allowed"]}
    eligible = payer & allowed
    selected = frozen.source.pc.subset(book,allowed)
    groups = dict(chain.cc.groups(selected["tickets"]))
    frozen.source.early.paired(groups)
    frozen.source.early.paired({k:[t for t in rows if t["event"] in eligible] for k,rows in groups.items()})
    alt = {chain.cap.key(t):t for t in selected["alternative"]}
    results = {}
    for k,items in groups.items():
        before = prior.reserve(items,eligible,alt,market,grid,seat)
        assert prior.summary(before)==archived[k]["baseline"]
        assert len(before["virtual"])==archived[k]["virtual"]
        if timing:
            assert all(before[field]==timing["accounts"][k][field] for field in ("accepted","virtual"))
        after = refilled(items,eligible,alt,market,grid,seat)
        results[k] = before,after
    return results


def capacity(book,broad,results,archived,market,grid,seat):
    """Diagnose extra capacity at identical original paid orders, then at the causal refills."""
    links = frozen.exact.reserve.match.links(book,broad)
    assert not links["absent"]
    mapping = links["mapping"]
    first,second = [dict(chain.cc.groups(row["tickets"])) for row in (book,broad)]
    joint = {}
    for k in first:
        joint[k],_ = (frozen.extra.frozen.align(first[k],second[k],mapping) if k=="all" else
                      frozen.exact.combine(first[k],second[k],set(mapping.values())))
        assert len(joint[k])==archived[k]["plans"]
    frozen.source.early.paired(joint)
    rows = {}
    for k,items in joint.items():
        before,after = results[k]
        actual = k in ("all","matched")
        def measure(record):
            return frozen.measure(items,record,market,grid,seat,actual)
        # The intermediate counterfactual retains only paid obligations.
        released = measure(dict(before,virtual=[]))
        current = measure(after)
        assert released["diagnostic"]["terminal"]>=archived[k]["diagnostic"]["terminal"]-1.e-5
        assert released["diagnostic"]["compatible"]>=archived[k]["diagnostic"]["compatible"]
        rows[k] = dict(original=archived[k]["diagnostic"],paid_only=released["diagnostic"],
                       refilled=current,movement=migration(before,after))
    return rows


def main(root):
    out = root/"okx26-mac-clock-release.json.gz"
    if out.exists():
        raise FileExistsError(out)
    archive = p.archive(SOURCE,SHA)
    timing = p.archive(frozen.pins.SOURCE,frozen.pins.SHA)
    old = p.archive(clock.SOURCE,clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    original = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    paid = timing["periods"]["recent"]["accounts"]["all"]
    assert eth_case(original["periods"]["recent"],paid)
    result,start = policy.weeks.watch.prior.baseline()
    assert all(o.sha(Path(path))==archive["sources"][Path(path).name] for path in
               (frozen.__file__,clock.__file__,clock.RULE,prior.__file__,policy.shadow.__file__,c.__file__))
    for doc in (archive,timing,old,daily,original):
        assert all(doc[k]==result[k] for k in ("versions","risk","costs"))
    closed = {k:(end,old["periods"][k]["contributions"]) for k,(_,end) in frozen.source.WINDOWS.items()
              if k!="recent"}
    periods = {}
    with tempfile.TemporaryDirectory() as tmp:
        observer,seat = clock.build(Path(tmp)),policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            base,_,broad,market,grid = start(name)
            book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
            archived = archive["periods"][name]
            ref = original["periods"][name]
            results = chronological(book,ref,closed,timing["periods"].get(name),archived,market,grid,observer,seat)
            before,after = results["all"]
            print(name,before["trades"],after["trades"],round(after["end"],2),round(after["max_dd"]*100,2),
                  flush=True)
            if name=="recent":
                assert eth_case(ref,before)==eth_case(ref,paid)
                result["eth"] = dict(before=eth_case(ref,before),after=eth_case(ref,after),
                                     signal=ref["proof"][ETH]["signal"])
            periods[name] = capacity(book,broad,results,archived,market,grid,seat)
            a = periods[name]["all"]
            print(name,"oracle",round(a["paid_only"]["terminal"],2),
                  round(a["refilled"]["diagnostic"]["terminal"],2),flush=True)
    result.update(periods=periods,windows=chain.WINDOWS,sources=dict(archive["sources"]),
                  inputs=[*archive["inputs"],SHA],diagnostics_only=["original","paid_only","refilled.diagnostic"])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,chain.__file__,chain.rc.__file__,
                                chain.fv.__file__,chain.cap.__file__,chain.cc.__file__])})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

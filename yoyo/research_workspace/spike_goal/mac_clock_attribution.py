"""Reconcile the calendar candidate's two most recent half-years without a new entry rule.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_clock_attribution <directory>
Use signed account marks through each boundary. Group realized net by actual
admission occupancy separately. No balance resets inside a window.
"""
from math import fsum, prod
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import local_calendar as cal
from . import mac_clock_release as archive
from . import observe as o
from . import peers as p

frozen,clock,policy = archive.frozen,archive.clock,archive.policy
check = frozen.exact.cost.check
LEFT,RIGHT = chain.WINDOWS["recent"][0],chain.WINDOWS["primary"][1]


def occupancy(items,record):
    """Label each paid entry by already admitted live seats, including earlier same-clock quotes."""
    paid = {r["event"]:r["net"] for r in record["accepted"]}
    virtual = set(record["virtual"])
    assert not virtual & paid.keys()
    held,roles = {},{}
    groups = dict(empty=[],with_virtual=[],with_funded=[])
    for t in sorted(items,key=frozen.exact.limit.order):
        k,s,i = t["event"],t["symbol"],t["i"]
        held = {coin:v for coin,v in held.items() if v["last"]>i}
        free = s not in held and len(held)<c.SLOTS
        assert free==(k in virtual or k in paid)
        if not free:
            continue
        if k in paid:
            role = "empty"
            if held:
                other, = held.values()
                role = "with_virtual" if other["event"] in virtual else "with_funded"
            roles[k] = role
            groups[role].append(paid[k])
        held[s] = t
    assert roles.keys()==paid.keys()
    data = {k:dict(n=len(v),win=sum(z>0 for z in v),net=fsum(v)) for k,v in groups.items()}
    check(fsum(v["net"] for v in data.values()),record["components"]["net"])
    return data,roles


def cuts(name,grid,curve):
    """Difference adjacent marked balances. Each boundary enters exactly once."""
    a,z = chain.WINDOWS[name]
    months = [cal.segment(grid,curve,i,j) for i,j in cal.months(a,z)]
    check(months[0]["before"],c.CAPITAL)
    check(months[-1]["after"],curve[-1])
    check(fsum(r["change"] for r in months),curve[-1]-c.CAPITAL)
    check(prod(1.+r["growth"] for r in months),curve[-1]/c.CAPITAL)
    data = dict(months=months)
    if name in ("primary","recent"):
        i,j = (a,LEFT) if name=="primary" else (RIGHT,z)
        data.update(common=cal.segment(grid,curve,LEFT,RIGHT),edge=cal.segment(grid,curve,i,j))
        check(data["common"]["change"]+data["edge"]["change"],curve[-1]-c.CAPITAL)
    if name=="recent":
        data["dec17_beijing"] = cal.segment(grid,curve,*cal.DAY)
    return data


def evaluate(name,book,market,grid,ref,closed,old,timing,obs,seat):
    eligible = policy.shadow.labels(book,ref["proof"])
    votes = clock.select(ref["proof"],closed,obs)
    if timing:
        assert votes==timing["proof"]
    keys = {k for k,v in votes.items() if v["allowed"]}
    pool = frozen.source.pc.subset(book,keys)
    groups = dict(chain.cc.groups(pool["tickets"]))
    frozen.source.early.paired(groups)
    alt = {chain.cap.key(t):t for t in pool["alternative"]}
    accounts = {}
    for label,items in groups.items():
        paid = archive.prior.reserve(items,eligible&keys,alt,market,grid,seat)
        assert archive.prior.summary(paid)==old[label]["baseline"]
        assert len(paid["virtual"])==old[label]["virtual"]
        if timing:
            assert all(paid[k]==timing["accounts"][label][k] for k in ("accepted","virtual"))
        roles,which = occupancy(items,paid)
        funded = [t for t in items if t["event"] in which]
        original = c.allocate(funded,market,grid,sample_at=slice(None))
        curve = original.pop("sampled_equity")
        assert all(paid[k]==v for k,v in original.items())
        row = dict(cuts(name,grid,curve),seats=roles,baseline=old[label]["baseline"])
        if name in ("primary","recent"):
            row.update(events=sorted(t["event"] for t in items if LEFT<t["time"]<=RIGHT),
                       funded=sorted(t["event"] for t in funded if LEFT<t["time"]<=RIGHT))
        if name=="recent":
            eth = archive.eth_case(ref,paid)
            if eth:
                row["eth"] = dict(eth,role=which[archive.ETH])
        accounts[label] = row
    return accounts


def compare(left,right):
    """Reconcile absolute changes and strip different initial equity from the common interval."""
    a,b = left["common"],right["common"]
    removed,added = left["edge"]["change"],right["edge"]["change"]
    carry = (b["before"]-a["before"])*a["growth"]
    different_path = b["before"]*(b["growth"]-a["growth"])
    delta = right["baseline"]["end"]-left["baseline"]["end"]
    check(delta,added-removed+carry+different_path)
    return dict(removed=removed,added=added,carry=carry,different_path=different_path,delta=delta,
                overlap=cal.overlap(left,right))


def main(root):
    out = root/"okx26-mac-clock-attribution.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(archive.SOURCE,archive.SHA)
    timing = p.archive(frozen.pins.SOURCE,frozen.pins.SHA)
    fixed = p.archive(clock.SOURCE,clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    assert all(result[k]==doc[k] for doc in (old,timing,fixed,daily,base) for k in ("versions","risk","costs"))
    for path in map(Path,[clock.__file__,clock.RULE,archive.prior.__file__,policy.shadow.seat.RULE,c.__file__]):
        assert old["sources"][path.name]==o.sha(path)
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in frozen.source.WINDOWS.items()
              if k!="recent"}
    periods = {}
    with tempfile.TemporaryDirectory() as tmp:
        obs,seat = clock.build(Path(tmp)),policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            raw,_,full,market,grid = start(name)
            book = policy.weeks.recover(raw,full,daily["periods"][name]["added"])
            periods[name] = evaluate(name,book,market,grid,base["periods"][name],closed,old["periods"][name],
                                     timing["periods"].get(name),obs,seat)
            a = periods[name]["all"]
            print(name,round(a["baseline"]["end"],2),[round(v["net"],2) for v in a["seats"].values()],flush=True)
    bridge = {k:compare(periods["primary"][k],r) for k,r in periods["recent"].items()}
    result.update(windows=chain.WINDOWS,periods=periods,bridge=bridge,inputs=[*old["inputs"],archive.SHA],
                  sources=dict(old["sources"]))
    files = [__file__,archive.__file__,cal.__file__,chain.__file__,chain.cc.__file__,chain.fv.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

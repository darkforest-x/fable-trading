"""Apply a confirmed H1 midpoint to earlier-swept V3 longs in the daily payer account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_watch_midpoint <directory>
The gate sees only a frozen earlier V4.2 box and the decision close. Reject
before virtual reservation. Forward close observations are reporting only.
"""
from collections import defaultdict
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

from . import after_m1 as chain
from . import capital as c
from . import mac_backward_capacity as early
from . import mac_middle_clocks as clocks
from . import mac_watch_four as desk
from . import observe as o
from . import peer_cloud_capital as pc
from . import peers as p
from . import week_inside as monday

audit = early.audit
policy = audit.policy
WINDOWS = {**early.rec.BASE.WINDOWS,**chain.WINDOWS}
LEVELS = ("upper","mid","high")


def checks(items,watches,market,grid,exe):
    """Use the latest strictly earlier lower crossing in the week, not a later revision."""
    index = defaultdict(list)
    for w in watches.values():
        index[w["symbol"],w["week"]].append(w)
    queries = {}
    for t in items:
        k,s = t["event"],t["symbol"]
        if t["draw"] or t["side"]!=1 or "V3" not in k.split("/"):
            continue
        j = t["i"]-1
        at = int(grid[j])
        week = clocks.prior.m.pace.week_window(at)["week"]
        assert at==t["time"]-o.FIVE and "/V3/"+s+"/"+week+"/" in "/"+k
        candidates = [v for v in index[s,week] if v["t"]<at]
        if not candidates:
            continue
        w = max(candidates,key=lambda v:v["t"])
        assert w["ready"]<=w["t"]-o.QUARTER and w["end_i"]==t["end_i"]
        assert w["previous"]>=w["line"]>w["low"] and 0<w["bottom"]<w["upper"]
        assert k not in queries
        queries[k] = dict(ready=w["ready"],crossing=w["t"],decision=at,bottom=w["bottom"],
                          upper=w["upper"],close=float(market[s][0][j]),parent=w["event"])
    proof = {}
    for (k,q),v in zip(queries.items(),clocks.mid.native.invoke(exe,list(queries.values()))):
        mid = (q["bottom"]+q["upper"])*.5
        assert v==(q["close"]>=mid)
        proof[k] = dict(q,keep=v,mid=mid)
    return proof


def earlier():
    engine,broad,market,grid,_,ref = early.load()
    source = p.archive(audit.SOURCE,early.SHA)["books"]
    chart = audit.echo.weekly(source["fixed"])
    raw,copies = chain.extend(source["standing"],chart,ref["mid"]["parents"])
    assert copies==ref["mid"]["copies"]
    base = audit.middle.joined(raw,broad,ref["peer"]["selection"]["added"])
    book = policy.weeks.recover(base,broad,ref["daily"]["added"])
    extra = p.archive(early.rec.SOURCE,audit.CONTEXT)
    batches = extra["fixed"]["batches"]
    index = {b["feed_sha"]:b for b in extra["cross"]["batches"]}
    run = early.rec.BASE.scope.scoped(audit.cross.cross.watches,chain=SimpleNamespace(WINDOWS=WINDOWS))
    sweeps = run(early.rec.NAME,batches,index,grid)
    assert len(sweeps)==ref["mid"]["events"]
    return engine,(book,market,grid,ref,sweeps)


def ledger(book,eligible,market,grid,exe):
    """Run the same signed marks, virtual reservation and paid adverse replay for each clock."""
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    groups = dict(chain.cc.groups(book["tickets"]))
    early.paired(groups)
    accounts = {}
    for label,items in groups.items():
        ref = chain.fv.value(items,alt,market,grid)
        paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in items}
        ref["bound"] = chain.mk.compute(items,paths)
        accounts[label] = policy.finance(items,eligible,ref,alt,market,grid,exe)
    return accounts


def first_close(px,grid,t,level):
    """Observe five-minute closes after the quote, including the last exit candle close."""
    i,j = t["i"],t["last"]
    assert grid[i]==t["time"] and px[i]==t["price"] and i<j<=t["end_i"]
    if px[i]>=level:
        return "already"
    return next((int(grid[n]) for n in range(i+1,j+1) if px[n]>=level),None)


def observation(t,q,market,grid):
    """Freeze the V4 high plus the V3 Monday midpoint and high before reading subsequent closes."""
    s = t["symbol"]
    week = clocks.prior.m.pace.week_window(q["decision"])
    box = monday.levels(s,week["start"])
    assert box["ready"]<=q["decision"]==t["time"]-o.FIVE
    levels = dict(upper=q["upper"],mid=box["mid"],high=box["high"])
    prices = market[s][0]
    hits = {k:first_close(prices,grid,t,v) for k,v in levels.items()}
    return dict(levels=levels,hits=hits,quote=t["price"],time=t["time"],last=int(grid[t["last"]]),
                exits=[{k:v[k] for k in ("exit_time","exit_price","reason")} for v in t["legs"]])


def report(book,proof,before,after,market,grid):
    """Restrict descriptions to funded trades. Controls test equal relative distances at their own prices."""
    groups = {k:{t["event"]:t for t in items} for k,items in chain.cc.groups(book["tickets"])}
    actual = groups["all"]
    observed = {}
    for label,account in (("before",before),("after",after)):
        rows = {}
        for t in account["accepted"]:
            k = t["event"]
            if k not in proof:
                continue
            a = actual[k]
            entry = observation(a,proof[k],market,grid)
            controls = {}
            if k in groups["matched"]:
                for control in ("random1","random2"):
                    other = groups[control][k]
                    assert a["symbol"]==other["symbol"] and other["side"]==a["side"]==1
                    controls[control] = {key:first_close(market[a["symbol"]][0],grid,other,
                                                other["price"]*(v/a["price"])) for key,v in entry["levels"].items()
                                         if entry["hits"][key]!="already"}
            rows[k] = dict(entry,keep=proof[k]["keep"],net=t["net"],controls=controls)
        observed[label] = rows
    assert all(v["keep"] for v in observed["after"].values())
    return observed


def evaluate(name,data,exe,observer):
    book,market,grid,ref,watches = data
    eligible = policy.shadow.labels(book,ref["proof"])
    assert sorted(eligible)==ref["eligible"]
    original = ledger(book,eligible,market,grid,exe)
    for k,a in original.items():
        for field in ("accepted","end","max_dd","components","stress_with_reservation","virtual","bound"):
            assert a[field]==ref["accounts"][k][field],(name,k,field)
    proof = checks(book["tickets"],watches,market,grid,observer)
    cut = int(grid[len(grid)//2])
    prefix = checks([t for t in book["tickets"] if t["time"]-o.FIVE<=cut],
                    {k:w for k,w in watches.items() if w["t"]<=cut},market,grid,observer)
    assert prefix=={k:q for k,q in proof.items() if q["decision"]<=cut}
    skip = {k for k,v in proof.items() if not v["keep"]}
    ids = set(ref["proof"])-skip
    chosen = pc.subset(book,ids)
    paid = ledger(chosen,eligible & ids,market,grid,exe)
    for label,a in paid.items():
        before = original[label]
        impact = chain.effect(before,a,set())
        assert abs(impact["delta"]+impact["lost"]-impact["freed"]-impact["resized"])<1.e-6
        a.update(migration=impact,previous=before["end"],previous_dd=before["max_dd"])
    a = paid["all"]
    observations = report(book,proof,original["all"],a,market,grid)
    print(name,len(proof),len(skip),a["trades"],round(a["max_dd"]*100,2),
          [round(v["end"],2) for v in paid.values()],flush=True)
    return dict(proof=proof,removed=sorted(skip),clipped=len(prefix),accounts=paid,observed=observations)


def main(root):
    out = root/"okx26-mac-watch-midpoint.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data,first = earlier()
    original = p.archive(desk.history.SOURCE,desk.history.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    sweep = p.archive(audit.cross.ROOT/"okx26-mac-first-cross-capital.json.gz",audit.cross.LEDGER)
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        exe = policy.shadow.seat.build(tmp)
        observer = clocks.mid.build(tmp)
        periods = {early.rec.NAME:evaluate(early.rec.NAME,first,exe,observer)}
        result,start = desk.watch.prior.baseline()
        assert all(result[k]==data[k]==original[k]==daily[k]==sweep[k] for k in ("risk","costs","versions"))
        for name in chain.WINDOWS:
            base,_,broad,market,grid = start(name)
            book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
            watches = sweep["periods"][name]["observed"]
            periods[name] = evaluate(name,(book,market,grid,original["periods"][name],watches),exe,observer)
    a,b = periods["primary"]["proof"],periods["recent"]["proof"]
    first_full = clocks.prior.m.pace.week_window(WINDOWS["recent"][0])["expires"]
    aligned = [k for k in a.keys()&b.keys() if a[k]["decision"]==b[k]["decision"]>=first_full]
    assert aligned and all(a[k]==b[k] for k in aligned)
    result.update(periods=periods,windows=WINDOWS,shared=len(aligned))
    result["inputs"].extend([early.SHA,early.VERIFIED,audit.CONTEXT,desk.history.SHA,policy.weeks.SHA,audit.cross.LEDGER])
    files = [__file__,clocks.__file__,clocks.mid.__file__,clocks.mid.RULE,policy.__file__,policy.weeks.__file__,
             policy.shadow.__file__,policy.shadow.seat.__file__,policy.shadow.seat.RULE,early.__file__,audit.__file__,
             monday.__file__,pc.__file__,c.__file__,audit.cross.cross.__file__,chain.__file__,chain.fv.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

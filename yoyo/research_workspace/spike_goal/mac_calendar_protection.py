"""Bound favorable protected price space in both calendar-admitted Mac books.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_calendar_protection <directory>
These are aggregate inequalities, not alternate fills or a trailing strategy.
Keep the original entry geometry and protection even for skipped candidates.
"""
from pathlib import Path
import sys
import tempfile

from . import mac_anchor_miss as saved
from . import mac_protected_first as first

rule,policy,frozen = saved.rule,saved.policy,saved.frozen
c,chain,p,o = saved.c,saved.chain,saved.p,saved.o
seats = first.seats
SOURCE = p.ROOT/"exp-spike-mac-protected-first-okx26-20261219-v1"/"okx26-mac-protected-first.json.gz"
SHA = "acdfa08e63c8bccaa8edb1a41ec63d7ea3ad89535010212229a7d3328a93f6f0"


def limits(rows,core,actual,market,prices):
    """Use common release breakpoints for the nested eligible sets only.

    Permit both positions to choose independent peak credits until the
    original stop. The inner bound keeps the first leg's existing horizon
    and prevents early slot release. Neither envelope includes ineligible
    offers or imposes any virtual-seat obligation.
    """
    clocks = sorted({t["i"] for t in rows})
    jobs = {}
    for t in rows:
        loose,fixed = first.narrow(t,market,prices,clocks)
        jobs[t["event"]] = [(t["i"],t["symbol"],v) for v in (loose,fixed)]
    assert len(jobs)==len(rows) and core<=jobs.keys()
    result = {}
    for k,allowed in (("calendar",core),("expanded",jobs.keys())):
        account = actual[k]
        assert {v["event"] for v in account["accepted"]}<=allowed
        outer,inner = [seats.bound([pair[i] for key,pair in jobs.items() if key in allowed]) for i in (0,1)]
        assert inner["n"]==outer["n"]==len(allowed)
        assert account["highest"]<=inner["ceiling"]+1e-5<=outer["ceiling"]+2e-5
        result[k] = dict(both=outer,first_fixed=inner,
                         realized={field:account[field] for field in ("end","highest","trades","win","max_dd")})
    for key in ("both","first_fixed"):
        assert result["calendar"][key]["ceiling"]<=result["expanded"][key]["ceiling"]+1e-5
    return result


def evaluate(name,inputs,daily,ref,gates,old,closed,obs,seat,meta,previous):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    active = {k for k,v in old["opposite"].items() if v["keep"]}
    extended,route = rule.source.audit.append(base,broad,active,rule.PREFIX)
    assert route==old["route"]
    labels = {**ref["proof"],**{k:gates[k.removeprefix(rule.PREFIX)] for k in route["added"]}}
    left = rule.replay(base,ref["proof"],closed,market,grid,obs,seat)
    right = rule.replay(extended,labels,closed,market,grid,obs,seat)
    assert left[3]==right[3]-set(route["added"])
    assert all(right[0][k]==v for k,v in left[0].items())
    assert {k:right[0][k] for k in route["added"]}==old["filtered"]
    groups = {k:[t for t in items if t["event"] in right[3]] for k,items in right[2].items()}
    rule.source.early.paired(groups)
    symbols = {t["symbol"] for items in groups.values() for t in items}
    assert all(meta[s]["ohlc_sha256"]==v for s,v in previous.items())
    prices = seats.prior.series(name,meta,symbols,market,grid)
    results = {}
    for k,rows in groups.items():
        a,b = left[1][k],right[1][k]
        assert rule.prior.summary(a)==old["accounts"][k]["baseline"]
        assert all(old["accounts"][k][f]==v for f,v in b.items())
        assert len(rows)==old["accounts"][k]["upper"]["eligible"]
        core = {t["event"]:t for t in left[2][k] if t["event"] in left[3]}
        assert core=={t["event"]:t for t in rows if t["event"] in left[3]}
        results[k] = limits(rows,set(core),dict(calendar=a,expanded=b),market,prices)
    return dict(accounts=results,ohlc={s:meta[s]["ohlc_sha256"] for s in sorted(symbols)},
                extra_symbols=sorted(symbols-previous.keys()))


def main(root):
    out = root/"okx26-mac-calendar-protection.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(saved.SOURCE,saved.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    excursion = p.archive(seats.SOURCE,seats.SHA)
    proof = p.archive(SOURCE,SHA)
    prior = policy.weeks.watch.prior
    result,start = prior.baseline()
    ledger,_,past,_,_ = chain.d.load()
    earlier = p.archive(prior.day.pace.diag.SOURCE,prior.day.pace.SOURCE)["early"]
    for doc in (old,fixed,daily,base,funding,excursion,proof,ledger):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    for path in map(Path,[rule.__file__,rule.clock.RULE,policy.shadow.seat.RULE,c.__file__]):
        assert old["sources"][path.name]==o.sha(path)
    for path in map(Path,[first.__file__,first.source.__file__,seats.__file__,seats.prior.__file__]):
        assert proof["sources"][path.name]==o.sha(path)
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    result.update(windows=chain.WINDOWS,hindsight_only=True,sources=dict(old["sources"]),
                  inputs=list(dict.fromkeys([*old["inputs"],saved.SHA,seats.SHA,SHA,prior.day.pace.SOURCE,
                                             *ledger["inputs"]])))
    files = [__file__,saved.__file__,first.__file__,first.source.__file__,seats.__file__,
             seats.prior.__file__,seats.prior.cost.__file__,chain.d.__file__,c.__file__]
    result["sources"].update({f.name:o.sha(f) for f in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        obs,seat = rule.clock.build(Path(tmp)),policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            meta = (earlier if name in earlier else past["4H"])[name]["instruments"]
            row = evaluate(name,start(name),daily["periods"][name],base["periods"][name],
                           funding["periods"][name]["full"]["proof"],old["periods"][name],closed,obs,seat,
                           meta,excursion["periods"][name]["ohlc"])
            result["periods"][name] = row
            print(name,[(v["both"]["n"],round(v["both"]["ceiling"],2),round(v["first_fixed"]["ceiling"],2))
                        for v in row["accounts"]["all"].values()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

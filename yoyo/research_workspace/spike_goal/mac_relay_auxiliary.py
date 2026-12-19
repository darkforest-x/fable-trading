"""Rebuild only the daily-watch weekly increment from the Mac M15 auxiliary feed.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_relay_auxiliary <directory>
Retain every unrelated opportunity and the independent historical rankings.
Restore the complete M15 stream before admission, including observations that
lost first arrival. Read the payer direction at each replacement signal.
"""
from math import fsum
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_anchor_miss as saved
from . import mac_m2_echo as echo
from . import mac_prior_funding as ticks
from . import mac_relay_prefix as prefix
from . import mac_two_pool_capital as pool
from . import mac_union as union
from . import observe as o
from . import peers as p

rule,policy,frozen = saved.rule,saved.policy,saved.frozen
watch = policy.weeks.watch
WEEK = watch.PREFIX+"Weekly/"
SOURCE = p.ROOT/"exp-spike-mac-relay-prefix-okx26-20261219-v1"/"okx26-mac-relay-prefix.json.gz"
SHA = "86f9af7205c9c17d492bd2bc7f8ebc79ab89ec2dbcc9c6faede21e74e75dfffc"


def replace(base,weekly,lookup,grid):
    """Keep the nonweekly book as the first representative of duplicate terms."""
    unchanged = {t["event"] for t in base["tickets"] if not t["draw"] and not t["event"].startswith(WEEK)}
    kept = rule.source.pc.subset(base,unchanged)
    proof = watch.qualify(weekly["tickets"],lookup,grid)
    assert all(v["signal"]%o.QUARTER==0 and k.startswith("V3/") for k,v in proof.items())
    book,route = rule.source.audit.append(kept,weekly,set(proof),WEEK)
    assert {t["event"] for t in book["tickets"] if not t["draw"]}==unchanged|set(route["added"])
    return book,proof,route


def attribution(before,after,old_group,new_group):
    """A shared origin need not imply the same quote, levels or control day."""
    def paid(account,items):
        index = {t["event"]:chain.cc.contract(t) for t in items}
        result = {index[r["event"]]:r for r in account["accepted"]}
        assert len(result)==account["trades"]
        return result
    a,b = paid(before,old_group),paid(after,new_group)
    def parts(rows,only):
        subset = [r for k,r in rows.items() if k in only]
        weekly = [r for r in subset if r["event"].startswith(WEEK)]
        return dict(n=len(subset),net=fsum(r["net"] for r in subset),weekly=len(weekly),
                    weekly_net=fsum(r["net"] for r in weekly))
    lost = parts(a,a.keys()-b.keys())
    gained = parts(b,b.keys()-a.keys())
    size = fsum(b[k]["net"]-v["net"] for k,v in a.items() if k in b)
    delta = after["end"]-before["end"]
    assert abs(gained["net"]-lost["net"]+size-delta)<1.e-6
    return dict(lost=lost,gained=gained,resized=size,delta=delta)


def compare_sources(base,weekly,route,added):
    """Separate later confirmations in a common origin quarter from unrelated additions."""
    def actual(book):
        return {t["event"]:t for t in book["tickets"] if not t["draw"] and t["event"].startswith(WEEK)}
    old = actual(base)
    new = {WEEK+t["event"]:t for t in weekly["tickets"] if not t["draw"] and WEEK+t["event"] in route["added"]}
    def group(k):
        _,symbol,week,model,origin = k.removeprefix(WEEK).split("/")
        return symbol,week,model,int(origin)*1000//o.QUARTER
    earlier = {group(k):t for k,t in old.items()}
    assert len(earlier)==len(old) and set(old)=={k for k in added if k.startswith(WEEK)}
    same,later = 0,0
    for k,t in new.items():
        if group(k) in earlier:
            previous = earlier[group(k)]
            assert t["time"]>=previous["time"]
            if t["time"]==previous["time"]:
                assert chain.cc.contract(t)==chain.cc.contract(previous)
                same += 1
            else:
                later += 1
    return dict(original=len(old),auxiliary=len(new),unchanged=same,later=later,
                other=len(new)-same-later,copies=len(route["copies"]),aliases=len(route["aliases"]))


def outcomes(event,accounts):
    return {key:next((r["net"] for r in v["accepted"] if r["event"]==event),None)
            for key,v in accounts.items()}


def evaluate(inputs,weekly,daily,ref,known,lookup,rates,begin,closed,engines,recent):
    raw,_,broad,market,grid = inputs
    obs,seat,settlement = engines
    base = policy.weeks.recover(raw,broad,daily["added"])
    decision,before,previous,eligible = rule.replay(base,ref["proof"],closed,market,grid,obs,seat)
    for name,v in before.items():
        assert rule.prior.summary(v)==known["accounts"][name]["baseline"]
    updated,proof,route = replace(base,weekly,lookup,grid)
    pool.verify_marks(updated,market,grid)
    changes = compare_sources(base,weekly,route,daily["added"])
    events = ticks.timeline(updated["tickets"],market,grid,rates,begin)
    labels = {k:policy.shadow.payer.project(v) for k,v in ticks.replay(events,settlement).items()}
    for k,v in ref["proof"].items():
        if not k.startswith(WEEK):
            assert labels[k]==v
    votes,after,groups,paid = rule.replay(updated,labels,closed,market,grid,obs,seat)
    assert all(votes[k]==v and (k in paid)==(k in eligible)
               for k,v in decision.items() if not k.startswith(WEEK))
    rule.source.early.paired({k:[t for t in ts if t["event"] in paid] for k,ts in groups.items()})
    data = {}
    for k,a in after.items():
        b = before[k]
        effect = attribution(b,a,previous[k],groups[k])
        data[k] = dict(original=rule.prior.summary(b),auxiliary=rule.prior.summary(a),
                       effect=effect,prior_virtual=len(b["virtual"]),virtual=len(a["virtual"]),
                       upper=rule.capacity(groups[k],paid,a,market,grid))
    result = dict(accounts=data,sources=changes,observed=proof,route=route,
                  original_eligible=len(eligible),auxiliary_eligible=len(paid))
    if recent:
        original = rule.archive.ETH
        later = "Weekly/V3/ETH-USDT-SWAP/2026-12-14/M2-A/1797469200"
        assert original not in labels and decision[original]["signal"]==1797469500000
        assert route["copies"][watch.PREFIX+later]==later
        assert votes[later]["signal"]==1797471900000
        detail = {k:outcomes(k,accounts) for k,accounts in ((original,before),(later,after))}
        result.update(eth=detail,eth_prior_late=outcomes(later,before),eth_later_eligible=later in paid)
        result["original_weekly_paid"] = sorted(v["event"] for v in before["all"]["accepted"]
                                                if v["event"].startswith(WEEK))
    return result


def main(root):
    out = root/"okx26-mac-relay-auxiliary.json.gz"
    if out.exists():
        raise FileExistsError(out)
    audit = p.archive(SOURCE,SHA)
    assert audit["sources"][Path(prefix.__file__).name]==o.sha(Path(prefix.__file__))
    watch_history = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    lookup = watch.calendar(watch_history["daily"]["watch"])
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    known = p.archive(saved.SOURCE,saved.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    old,_,books,fees,rolling = chain.d.load()
    past = p.archive(union.ROOT/"okx26-early-mac.json.gz",union.SHA)
    early = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    for doc in (known,base,past,old,fixed,watch_history):
        assert all(doc[k]==result[k] for k in ("versions","risk","costs"))
    closed = {n:(end,fixed["periods"][n]["contributions"]) for n,(_,end) in rule.source.WINDOWS.items()
              if n!="recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        engines = rule.clock.build(folder),policy.shadow.seat.build(folder),ticks.build(folder)
        for name,(begin,_) in chain.WINDOWS.items():
            earlier = name in chain.early.history.WINDOWS
            source = past["periods"][name] if earlier else books["15m"][name]
            rates = early if earlier else rolling["funding"] if name=="recent" else fees
            row = evaluate(start(name),echo.weekly(source),watch_history["periods"][name],base["periods"][name],
                           known["periods"][name],lookup,rates,begin,closed,engines,name=="recent")
            result["periods"][name] = row
            print(name,row["sources"],[round(v["auxiliary"]["end"],2) for v in row["accounts"].values()],flush=True)
    latest = result["periods"]["recent"]
    assert latest["sources"]["original"]==sum(audit["counts"]["added"].values())
    assert latest["original_weekly_paid"]==sorted(watch.PREFIX+k for k,v in audit["observations"].items()
                                                    if v["paid"])
    inputs = [*known["inputs"],saved.SHA,union.SHA,*old["inputs"],chain.early.RATES,
              rule.clock.SHA,policy.weeks.SHA,frozen.extra.frozen.SHA,SHA]
    result.update(windows=chain.WINDOWS,inputs=list(dict.fromkeys(inputs)),sources=dict(known["sources"]))
    files = [__file__,watch.__file__,pool.__file__,echo.__file__,echo.lr.w.__file__,rule.__file__,
             rule.source.audit.__file__,ticks.__file__,ticks.RULE,policy.shadow.payer.__file__,
             rule.source.pc.__file__,chain.cc.__file__,c.__file__]
    result["sources"].update({f.name:o.sha(f) for f in map(Path,files)})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

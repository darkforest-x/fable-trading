"""Admit the H8 monthly native stream to the Mac calendar account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_calendar_eight <directory>
Restore signed receipts, including controls, without polling an exchange.
Use the H8 signal close for prior funding and rankings, not the monthly
origin or the delayed entry. Preserve all original terms and priorities.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_anchor_miss as history
from . import mac_eight_month_capital as eight
from . import mac_prior_funding as funds
from . import mac_prior_payer as payer

rule,policy,chain = history.rule,history.policy,history.chain
p,o,c = history.p,history.o,history.c
SOURCE = p.ROOT/"exp-spike-mac-eight-month-okx26-20261219-v1"/"okx26-mac-eight-month-capital.json.gz"
SHA = "ca1c89f1989f1babd352cef5e8a79dd2fc99cd5ec2544edf2b1c34349e9d2056"


def source_ids(rows,grid,window):
    """Reject off-clock offers and cross-week holding horizons before merging."""
    ids = set()
    start,end = window
    for t in rows:
        if t["draw"]:
            continue
        at = t["time"]-o.FIVE
        assert start<=at<end and at%eight.signal.STEP==0 and t["i"]>0
        assert grid[t["i"]-1]==at and grid[t["i"]]==t["time"]
        assert grid[t["end_i"]]==min(end,eight.m.pace.week_window(at)["expires"])>t["time"]
        assert t["event"].startswith("V3/") and t["model"] in ("M2-A","M4-A") and t["side"]==1
        assert t["event"] not in ids
        ids.add(t["event"])
    return ids


def prior(rows,market,grid,rates,start,funding,direction):
    events = funds.timeline(rows,market,grid,rates,start)
    proof = funds.replay(events,funding)
    cut = grid[len(grid)//2]
    assert funds.replay([v for v in events if v["time"]<=cut],funding)=={
        k:v for k,v in proof.items() if v["signal"]<=cut}
    decisions = {k:payer.project(v) for k,v in proof.items()}
    assert funds.day.pool.native.invoke(direction,list(decisions.values()))==[
        v["keep"] for v in decisions.values()]
    return decisions


def evaluate(name,inputs,daily,ref,old,monthly,source,closed,rates,tools):
    clock,seat,funding,direction = tools
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    original,before,groups,paid = rule.replay(base,ref["proof"],closed,market,grid,clock,seat)
    for k,a in before.items():
        assert rule.prior.summary(a)==old["accounts"][k]["baseline"]
    eight.half.pool.verify_marks(monthly,market,grid)
    chain.check_book(monthly,source["standalone"],market,grid)
    ids = source_ids(monthly["tickets"],grid,chain.WINDOWS[name])
    assert len(ids)==source["source_count"]
    full,route = rule.source.audit.append(base,monthly,ids,eight.PREFIX)
    added = set(route["added"])
    proof = prior(full["tickets"],market,grid,rates,chain.WINDOWS[name][0],funding,direction)
    assert proof.keys()==original.keys()|added and all(proof[k]==v for k,v in ref["proof"].items())
    choices,after,merged,eligible = rule.replay(full,proof,closed,market,grid,clock,seat)
    assert eligible-added==paid and all(choices[k]==v for k,v in original.items())
    rule.source.early.paired({k:[t for t in ts if t["event"] in eligible] for k,ts in merged.items()})
    for k,a in after.items():
        impact = chain.effect(before[k],a,added)
        funded = [t for t in a["accepted"] if t["event"] in added]
        assert len(funded)==impact["added"] and all(t["event"] in eligible for t in funded)
        a.update(baseline=rule.prior.summary(before[k]),impact=impact,candidates=len(merged[k]),
                 prior_upper=rule.capacity(groups[k],paid,before[k],market,grid),
                 upper=rule.capacity(merged[k],eligible,a,market,grid))
        assert a["prior_upper"]["terminal"]<=a["upper"]["terminal"]+1e-5
    eth = {}
    if rule.archive.ETH in original:
        eth = dict(before=rule.archive.eth_case(ref,before["all"]),after=rule.archive.eth_case(ref,after["all"]))
    return dict(accounts=after,source_count=len(ids),new_eligible=len(eligible-paid),route=route,
                proof={k:dict(proof[k],allowed=choices[k]["allowed"]) for k in sorted(added)},eth=eth)


def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-mac-calendar-eight.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(history.SOURCE,history.SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(history.frozen.extra.frozen.SOURCE,history.frozen.extra.frozen.SHA)
    archive = p.archive(SOURCE,SHA)
    result,start = policy.weeks.watch.prior.baseline()
    stored,_,_,fees,rolling = chain.d.load()
    early = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    for doc in (old,fixed,daily,base,archive,stored):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    assert archive["period"]=="8H" and eight.DIGEST in archive["inputs"]
    assert {k:tuple(v) for k,v in archive["windows"].items()}==chain.WINDOWS
    for path in map(Path,[eight.__file__,eight.signal.__file__,nt.__file__,eight.half.__file__,
                           eight.half.pool.__file__,chain.__file__,chain.cap.__file__,c.__file__]):
        assert archive["sources"][path.name]==o.sha(path)
    for path in map(Path,[rule.__file__,rule.clock.RULE,rule.prior.__file__,policy.shadow.seat.RULE,c.__file__]):
        assert old["sources"][path.name]==o.sha(path)
    closed = {n:(end,fixed["periods"][n]["contributions"]) for n,(_,end) in rule.source.WINDOWS.items()
              if n!="recent"}
    result.update(windows=chain.WINDOWS,sources=dict(old["sources"]),
                  inputs=list(dict.fromkeys([*old["inputs"],history.SHA,SHA,chain.early.RATES,*stored["inputs"]])),
                  swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    files = [__file__,history.__file__,eight.__file__,eight.signal.__file__,nt.__file__,eight.half.pool.__file__,
             funds.__file__,funds.RULE,payer.__file__,payer.RULE,chain.d.__file__,chain.cap.__file__]
    result["sources"].update({f.name:o.sha(f) for f in map(Path,files)})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        tools = rule.clock.build(folder),policy.shadow.seat.build(folder),funds.build(folder),payer.build(folder)
        for name in chain.WINDOWS:
            rates = early if name in chain.early.history.WINDOWS else rolling["funding"] if name=="recent" else fees
            row = evaluate(name,start(name),daily["periods"][name],base["periods"][name],old["periods"][name],
                           archive["monthly"][name],archive["periods"][name],closed,rates,tools)
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name,row["source_count"],row["new_eligible"],a["impact"]["added"],
                  round(a["end"],2),round(a["max_dd"]*100,2),round(a["upper"]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

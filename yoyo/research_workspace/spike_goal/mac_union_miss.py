"""Test a missing quote in the frozen Mac union, with free hindsight reselection.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_union_miss <directory>
Pure capacity diagnostic on the paid-agreement Nautilus receipts. No order
lists or future-derived admission flags leave this module. Keep the 27
independent voter histories fixed, even if a downstream quote is lost.
"""
from math import prod
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_paid_agreement as previous

bank,exact,c = previous.bank,previous.exact,previous.c
chain,p,o = previous.chain,previous.p,previous.o
SOURCE = p.ROOT/"exp-spike-mac-paid-agreement-okx26-20261219-v1"/"okx26-mac-paid-agreement.json.gz"
SHA = "a6276024b58e43047043f6f047da8690b75b9a7bd3d5e40697cacad3cd96a1b6"
TARGET,EPS = 100000.,1e-5


def components(rows):
    """All releases at a quote precede admissions, even on shifted clocks."""
    group,until = [],-1
    for t in sorted(rows,key=exact.limit.order):
        assert 0<=t["i"]<t["last"]
        if group and t["i"]>=until:
            yield group
            group = []
        group.append(t)
        until = max(until,t["last"])
    if group:
        yield group


def solve(rows,paths,mandatory=False):
    if not rows:
        return c.CAPITAL,[]
    signed,sizes = zip(*(paths[t["event"]] for t in rows))
    must = set(range(len(rows))) if mandatory else set()
    end,ids,_ = exact.solve(rows,signed,sizes,must)
    return end,[rows[i] for i in ids]


def at_risk(witness,paths,total):
    """If omitting a whole flat-to-flat section still passes, every single miss
    in it has a feasible surviving selection. Never extend this lower bound
    into a claim that any omitted opportunity is necessary.
    """
    factors,check = [],set()
    for rows in components(witness):
        end,_ = solve(rows,paths,mandatory=True)
        factor = end/c.CAPITAL
        factors.append(factor)
        if total/factor<=TARGET+EPS:
            check.update(t["event"] for t in rows)
    exact.cost.check(c.CAPITAL*prod(factors),total)
    return check


def combine(blocks):
    """Use signed optimal bank at prior flat boundaries. Within each block
    the peak envelope grants asynchronous positive marks and free losses.
    """
    end,peak = c.CAPITAL,c.CAPITAL
    for value,upper in blocks:
        assert c.CAPITAL-EPS<=value<=upper+EPS
        peak = max(peak,end*upper/c.CAPITAL)
        end *= value/c.CAPITAL
    return end,max(end,peak)


def diagnose(rows,paths,reference,verify):
    assert len(rows)==len({t["event"] for t in rows}) and rows
    baseline = reference["terminal"]["end"]
    ceiling = reference["peak_upper"]
    n = len(rows)
    stats = dict(candidates=n,terminal=baseline,peak_upper=ceiling,
                 original_trades=reference["terminal"]["trades"],reoptimized=0,
                 terminal_impossible=0,peak_impossible=0,peak_unresolved=0)
    assert baseline<=ceiling+EPS
    if ceiling<TARGET-EPS:
        # Removing an option cannot increase the attainable set.
        return dict(stats,terminal_impossible=n,peak_impossible=n)
    assert baseline>TARGET+EPS
    groups = list(components(rows))
    solutions = [solve(g,paths) for g in groups]
    witness = [t for _,chosen in solutions for t in chosen]
    exact.cost.check(c.CAPITAL*prod(v/c.CAPITAL for v,_ in solutions),baseline)
    verify(witness,baseline)
    pending = at_risk(witness,paths,baseline)
    stats["reoptimized"] = len(pending)
    if not pending:
        return stats
    positive = {k:np.maximum(v[0],0.)+1e-12 for k,v in paths.items()}
    def upper(group):
        return chain.mk.compute(group,positive)["peak"] if group else c.CAPITAL
    blocks = [(v,upper(g)) for g,(v,_) in zip(groups,solutions)]
    total,peak = combine(blocks)
    exact.cost.check(total,baseline)
    stats["peak_upper"] = min(ceiling,peak)
    worst,lowest,trace = baseline,ceiling,None
    for i,group in enumerate(groups):
        for t in group:
            if t["event"] not in pending:
                continue
            pending.remove(t["event"])
            rest = [u for u in group if u["event"]!=t["event"]]
            value,chosen = solve(rest,paths)
            end = baseline/blocks[i][0]*value
            assert end<=baseline+EPS and abs(end-TARGET)>EPS
            if end>TARGET:
                continue
            stats["terminal_impossible"] += 1
            adjusted = blocks.copy()
            adjusted[i] = value,upper(rest)
            settled,limit = combine(adjusted)
            exact.cost.check(settled,end)
            limit = min(ceiling,limit)
            assert end<=limit+EPS
            stats["peak_impossible" if limit<TARGET-EPS else "peak_unresolved"] += 1
            lowest = min(lowest,limit)
            if end<worst:
                worst = end
                trace = [u for j,(_,old) in enumerate(solutions) for u in (chosen if i==j else old)]
                assert t["event"] not in {u["event"] for u in trace}
    assert not pending
    if trace is not None:
        verify(trace,worst)
        stats.update(worst_terminal=worst,lowest_failed_peak_bound=lowest)
    assert stats["terminal_impossible"]==stats["peak_impossible"]+stats["peak_unresolved"]
    return stats


def audit(inputs,docs,raw,closed,tools,ref,old):
    obs,seat,exe = tools
    roster = bank.policies(inputs,docs,raw,closed,obs,seat)
    market,grid = inputs[3:]
    messages,_,_ = previous.collect(roster,ref,market,grid)
    counts = previous.confirm(exe,messages)
    assert sum(counts.values())==old["votes"]
    groups = {k:[t for t in ts if t["event"] in counts] for k,ts in roster["broad"][0].items()}
    previous.early.paired(groups)
    def verify(witness,end):
        account = c.allocate(witness,market,grid)
        assert not account["skips"] and account["trades"]==len(witness)
        exact.cost.check(end,account["end"])
    results = {}
    for key,items in groups.items():
        a = old["accounts"][key]
        assert len(items)==a["chronological"]["union"]["candidates"]
        paths = {t["event"]:(exact.limit.hull.signed(t,market,grid),
                               exact.limit.rank.exposure(t,market)) for t in items}
        results[key] = diagnose(items,paths,a["hindsight_only"]["union"],verify)
    return results


def main(root):
    out = root/"okx26-mac-union-miss.json.gz"
    if out.exists():
        raise FileExistsError(out)
    before = p.archive(SOURCE,SHA)
    switch = p.archive(previous.SOURCE,previous.SHA)
    policy = bank.policy
    result,start = policy.weeks.watch.prior.baseline()
    day = policy.shadow.payer.source.day
    original = p.archive(day.m.M5,day.pool.LEDGER)
    assert all(result[k]==original[k]==before[k]==switch[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in before["windows"].items()}==chain.WINDOWS
    for path in map(Path,[previous.__file__,previous.RULE,bank.__file__,c.__file__,exact.__file__,
                          exact.limit.hull.__file__,exact.limit.rank.__file__,chain.mk.__file__,chain.mk.oc.__file__]):
        assert before["sources"][path.name]==o.sha(path)
    docs = {}
    for key,sha in bank.PINS.items():
        path = p.ROOT/f"exp-spike-mac-{key}-okx26-20261219-v1"/f"okx26-mac-{key}.json.gz"
        raw = p.archive(path,sha)
        assert sha in before["inputs"] and all(result[k]==raw[k] for k in ("versions","costs","risk"))
        docs[key] = raw["periods"] if key not in bank.WIDE else {
            n:dict(accounts=v["accounts"]) for n,v in raw["periods"].items()}
    closed = {n:(end,docs["watch-coin"][n]["contributions"])
              for n,(_,end) in bank.rule.source.WINDOWS.items() if n!="recent"}
    result.update(windows=chain.WINDOWS,inputs=[*before["inputs"],SHA],sources=dict(before["sources"]),
                  hindsight_only=True,swift_version=subprocess.check_output(["swiftc","--version"],text=True))
    result["sources"][Path(__file__).name] = o.sha(Path(__file__))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        tools = bank.rule.clock.build(folder),policy.shadow.seat.build(folder),previous.build(folder)
        for name in chain.WINDOWS:
            data = {k:v[name] for k,v in docs.items()}
            row = audit(start(name),data,original["periods"][name]["accounts"],closed,tools,
                        switch["periods"][name]["accounts"],before["periods"][name])
            result["periods"][name] = row
            print(name,[(k,r["terminal_impossible"],r["peak_impossible"]) for k,r in row.items()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

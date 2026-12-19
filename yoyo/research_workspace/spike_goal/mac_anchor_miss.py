"""Miss the same source payment wherever filled in both Mac candidate books.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_anchor_miss <directory>
Reuse the native receipts and unaltered independent shadows. All removals are
isolated payment failures. The published half-year rank never sees the stress.
"""
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_failed_anchor as rule
from . import mac_watch_one_miss as miss
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-failed-anchor-okx26-20261219-v1"/"okx26-mac-failed-anchor.json.gz"
SHA = "c87357811bc6f28c01779d9448ae2b5789bf645ee231948a7979b3e5cf9886cc"
policy,frozen = rule.policy,rule.frozen
UNI = "D1Watch/Mac15/V3/UNI-USDT-SWAP/2026-12-07/M1-C/1796975100"


def summary(account,cases):
    """The own-book denominator excludes events paid only by the other arm."""
    paid = {v["event"]:v["net"] for v in account["accepted"]}
    assert len(paid)==account["trades"] and paid.keys()<=cases.keys()
    for k,r in cases.items():
        assert r["trades"]==len(paid)-int(k in paid)
        if k not in paid:
            assert miss.compact(r)==miss.compact(account)
    worst = min(paid,key=lambda k:(cases[k]["end"],k))
    return dict(actual=miss.compact(account),minimum=cases[worst]["end"],worst=worst,
                losses=sum(cases[k]["end"]<c.CAPITAL for k in paid),
                worst_dd=max(cases[k]["max_dd"] for k in paid),
                resizing=cases[worst]["end"]-account["end"]+paid[worst],lost=paid[worst])


def contrast(left,right):
    """Compare paired failures over the union, preserving any original no-trade."""
    assert left.keys()==right.keys() and left
    delta = {k:right[k]["end"]-r["end"] for k,r in left.items()}
    worst = min(delta,key=lambda k:(delta[k],k))
    return dict(count=len(delta),better=sum(d>0 for d in delta.values()),
                tied=sum(d==0 for d in delta.values()),worst=worst,
                minimum=delta[worst],maximum=max(delta.values()))


def stress(prepared,events,market,grid,seat):
    book,(decisions,accounts,groups,eligible) = prepared
    keys = {k for k,v in decisions.items() if v["allowed"]}
    alt = {chain.cap.key(t):t for t in book["alternative"] if t["event"] in keys}
    out = {}
    for label,items in groups.items():
        ref = accounts[label]
        cases = miss.scenarios(items,eligible,events,ref,alt,market,grid,seat)
        stats = summary(ref,cases) if label=="all" else None
        changed = sum(any(v[f]!=v["adverse"][f] for f in v["adverse"]) for v in cases.values())
        out[label] = dict(summary=stats,cases=cases,baseline=miss.compact(ref),stress_changes=changed)
    return out


def evaluate(inputs,daily,ref,funding,old,closed,obs,seat):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    picked = {k for k,v in old["opposite"].items() if v["keep"]}
    full,route = rule.source.audit.append(base,broad,picked,rule.PREFIX)
    assert route==old["route"]
    labels = dict(ref["proof"])
    for k in route["added"]:
        labels[k] = funding[k.removeprefix(rule.PREFIX)]
    left = rule.replay(base,ref["proof"],closed,market,grid,obs,seat)
    right = rule.replay(full,labels,closed,market,grid,obs,seat)
    assert {k:right[0][k] for k in route["added"]}==old["filtered"]
    for label,account in old["accounts"].items():
        assert rule.prior.summary(left[1][label])==account["baseline"]
        assert all(account[k]==v for k,v in right[1][label].items())
        assert chain.effect(left[1][label],right[1][label],set(route["added"]))==account["effect"]
    events = sorted({t["event"] for arm in (left,right) for t in arm[1]["all"]["accepted"]})
    a = stress((base,left),events,market,grid,seat)
    b = stress((full,right),events,market,grid,seat)
    delta = {k:contrast(a[k]["cases"],b[k]["cases"]) for k in a}
    return dict(calendar=a,expanded=b,deltas=delta)


def main(root):
    out = root/"okx26-mac-anchor-miss.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    fixed = p.archive(rule.clock.SOURCE,rule.clock.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    base = p.archive(frozen.extra.frozen.SOURCE,frozen.extra.frozen.SHA)
    funding = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    result,start = policy.weeks.watch.prior.baseline()
    for doc in (old,fixed,daily,base,funding):
        assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
    for path in map(Path,[rule.__file__,rule.clock.RULE,rule.prior.__file__,policy.shadow.seat.RULE,c.__file__]):
        assert old["sources"][path.name]==o.sha(path)
    closed = {k:(end,fixed["periods"][k]["contributions"]) for k,(_,end) in rule.source.WINDOWS.items()
              if k!="recent"}
    periods = {}
    with tempfile.TemporaryDirectory() as tmp:
        obs,seat = rule.clock.build(Path(tmp)),policy.shadow.seat.build(Path(tmp))
        for name in chain.WINDOWS:
            row = evaluate(start(name),daily["periods"][name],base["periods"][name],
                           funding["periods"][name]["full"]["proof"],old["periods"][name],closed,obs,seat)
            periods[name] = row
            a,b = [row[k]["all"]["summary"] for k in ("calendar","expanded")]
            print(name,a["losses"],b["losses"],round(a["minimum"],2),round(b["minimum"],2),
                  row["deltas"]["all"]["better"],row["deltas"]["all"]["count"],flush=True)
    cases = periods["recent"]["expanded"]["all"]["cases"]
    assert UNI in old["periods"]["recent"]["accounts"]["all"]["effect"]["indirect"]
    assert {UNI,rule.archive.ETH}<=cases.keys()
    result.update(windows=chain.WINDOWS,periods=periods,sources=dict(old["sources"]),
                  inputs=[*old["inputs"],SHA],examples=[UNI,rule.archive.ETH])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,miss.__file__])})
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

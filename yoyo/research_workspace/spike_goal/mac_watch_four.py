"""Allow V4.2 longs under the same daily recovery as existing V3 follow-through.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_watch_four <directory>
No new fills. Use signed native receipts, original draw cohorts and the two-seat
Swift reservation replay. The eligible envelope is an offline diagnostic only.
"""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

from . import after_m1 as chain
from . import capital as c
from . import mac_daily_watch as watch
from . import mac_half_follow as scope
from . import mac_preserve_watch as history
from . import mac_watch_payer as policy
from . import observe as o
from . import peers as p

PREFIX = "D1WatchFour/"
ARMS = {"V4.2","V4.2-both"}
EARLY = "D1Watch/Weekly/V3/ETH-USDT-SWAP/2026-12-14/M2-A/1797467400"
mid = watch.prior.seat.mid


def eth_case(account):
    """The daily baseline admitted 09:05 and skipped the older 09:45 reference."""
    disposition = mid.half.add.obs.disposition
    return dict(first=disposition(account,EARLY),later=disposition(account,mid.mixed.ETH))


def confirmations(items,lookup,grid):
    """Use the last closed D1 watch as of signal time. Same-close births do not count."""
    selected = {}
    for t in items:
        if t["draw"] or t["side"]!=1:
            continue
        k,s = t["event"],t["symbol"]
        parts = set(k.split("/"))
        arms = parts & ARMS
        if not arms:
            continue
        assert len(arms)==1 and "V3" not in parts and k not in selected
        at = t["time"]-o.FIVE
        assert t["i"]>0 and grid[t["i"]-1]==at
        day = at-at%p.DAY
        previous = lookup.get((s,day-p.DAY),{})
        modes = []
        for arm,v in lookup.get((s,day),{}).items():
            if at==day and (arm not in previous or
                            any(v[q]!=previous[arm][q] for q in ("key","origin","ready"))):
                continue
            modes.append(arm)
        if modes:
            selected[k] = dict(symbol=s,signal=at,day=day,modes=sorted(modes),
                               model=t["model"],source=next(iter(arms)))
    return selected


def join(base,broad,added,proof,full):
    """Carry only economic representatives, including their independent clock controls."""
    keys = {k.removeprefix(PREFIX) for k in added}
    assert {PREFIX+k for k in keys}==set(added) and not set(added).intersection(proof)
    book = {kind:base[kind]+[dict(t,event=PREFIX+t["event"]) for t in broad[kind] if t["event"] in keys]
            for kind in ("tickets","alternative")}
    assert not chain.cp.representatives(book["tickets"])
    funding = {**proof,**{PREFIX+k:full[k] for k in keys}}
    return book,policy.shadow.labels(book,funding)


def evaluate(name,inputs,daily,gates,lookup,exe,prior):
    raw,_,broad,market,grid = inputs
    base = policy.weeks.recover(raw,broad,daily["added"])
    proof = confirmations(broad["tickets"],lookup,grid)
    current = (base,daily["accounts"],broad,market,grid)
    # Bind only the reporting reference on the archived comparison helper.
    extension = scope.scoped(mid.extension,mixed=SimpleNamespace(ETH=EARLY))
    merged = extension(name,current,broad,set(proof),PREFIX)
    cases = {}
    if name=="recent":
        before = eth_case(daily["accounts"]["all"])
        after = eth_case(merged["accounts"]["all"])
        assert "net" in before["first"] and before["later"]=={"skip":"busy"}
        assert before["first"]==merged["eth"]["before"] and after["first"]==merged["eth"]["after"]
        cases = dict(before=before,after=after)
    added = set(merged["added"])
    book,eligible = join(base,broad,added,prior["proof"],gates["full"]["proof"])
    assert eligible-added==set(prior["eligible"])
    chain.check_book(book,merged["accounts"],market,grid)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    accounts = {}
    for label,items in chain.cc.groups(book["tickets"]):
        before = prior["accounts"][label]
        new = policy.finance(items,eligible,merged["accounts"][label],alt,market,grid,exe)
        impact = chain.effect(before,new,added)
        usable = [t for t in items if t["event"] in eligible]
        paths = {t["event"]:chain.mk.fractions(t,market,grid) for t in usable}
        ceiling = chain.mk.compute(usable,paths)
        assert new["highest"]<=new["bound"]["peak"]+1.e-5<=ceiling["peak"]+2.e-5
        accounts[label] = dict(new,prior_end=before["end"],prior_dd=before["max_dd"],
                               extension=impact,eligible_bound=ceiling)
    return dict(proof=proof,eligible=sorted(eligible),accounts=accounts,shadow=merged["accounts"],eth=cases,
                **{k:merged[k] for k in ("added","copies","aliases","models","btc_roundoff")})


def main(root):
    out = root/"okx26-mac-watch-four.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = watch.prior.baseline()
    prior = p.archive(history.SOURCE,history.SHA)
    daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
    gates = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
    shadow = p.archive(policy.SOURCE,policy.SHA)
    for doc in (prior,daily,gates,shadow):
        assert all(doc[k]==result[k] for k in ("risk","versions","costs"))
        assert {k:tuple(v) for k,v in doc["windows"].items()}==chain.WINDOWS
    assert {policy.weeks.SHA,policy.shadow.SHA,policy.SHA}<=set(prior["inputs"])
    assert daily["sources"]["mac_daily_watch.py"]==o.sha(Path(watch.__file__))
    for f in map(Path,[policy.__file__,policy.shadow.__file__,policy.shadow.seat.RULE,policy.weeks.__file__]):
        assert prior["sources"][f.name]==o.sha(f)
    result["inputs"].extend([history.SHA,policy.weeks.SHA,policy.shadow.SHA,policy.SHA])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,policy.__file__,watch.__file__,
        policy.shadow.__file__,policy.weeks.__file__,policy.shadow.seat.RULE,history.__file__,
        chain.__file__,chain.mk.__file__,scope.__file__,mid.__file__,mid.mixed.__file__,c.__file__])})
    lookup = watch.calendar(daily["daily"]["watch"])
    with tempfile.TemporaryDirectory() as folder:
        exe = policy.shadow.seat.build(Path(folder))
        for name in chain.WINDOWS:
            inputs = start(name)
            left,source = daily["periods"][name],gates["periods"][name]
            original = policy.evaluate(inputs,left,source,shadow["periods"][name]["core"],lookup,exe)
            assert original==prior["periods"][name]
            row = evaluate(name,inputs,left,source,lookup,exe,original)
            result["periods"][name] = row
            a = row["accounts"]["all"]
            print(name,len(row["proof"]),len(row["added"]),a["trades"],round(a["end"],2),
                  round(a["eligible_bound"]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

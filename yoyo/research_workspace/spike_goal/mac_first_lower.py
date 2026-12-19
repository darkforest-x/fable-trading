"""Admit only the first lower-half V3 M2-A confirmation per frozen wick.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_first_lower <directory>
The first observed batch consumes the supplement even if a prior account
order represents it or a seat is busy. No price path is used in admission.
"""
from collections import Counter
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_dual_wick as paired
from . import mac_lower_half as prior
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-lower-half-okx26-20261219-v1"/"okx26-mac-lower-half.json.gz"
SHA = "66ca543435a780299cbead9288dee965d64a23e925d5d1411842b88069c05910"
source,early,policy = prior.source,prior.early,prior.policy


def first(proof):
    """Process only confirmation times, symbols and pre-quote crossing facts."""
    seen,selected = {},{}
    for k,v in sorted(proof.items(),key=lambda kv:kv[1]["signal"]):
        keep = False
        if v["keep"]:
            key = v["symbol"],v["box"]["crossing"]
            assert key[1]<v["signal"]
            keep = seen.setdefault(key,v["signal"])==v["signal"]
        selected[k] = dict(v,keep=keep)
    return selected


def signals(name,book,market,grid,feed,exe):
    watch,original = feed
    proof = prior.signals(name,book,market,grid,watch,exe)
    assert proof==original
    selected = first(proof)
    cut = int(grid[len(grid)//2])
    assert first({k:v for k,v in proof.items() if v["signal"]<=cut})=={
        k:v for k,v in selected.items() if v["signal"]<=cut}
    return selected


def paired_hits(sets):
    """Two-sided sign swap at the NY week level, one control at a time.

    This diagnostic refers to previously described in-sample upper closes.
    All coins in a week change labels together. It is not an entry rule.
    """
    result = {}
    for arm in ("random1","random2"):
        diffs = Counter()
        hits = controls = pairs = 0
        for selected,observations in sets:
            for k,row in selected.items():
                if not row["keep"]:
                    continue
                info = observations[k]
                if arm not in info["arms"] or info["entry"]["hits"]["upper"]=="already":
                    continue
                week = source.clocks.prior.m.pace.week_window(row["signal"])["week"]
                a = int(info["entry"]["hits"]["upper"] is not None)
                b = int(info["arms"][arm]["hits"]["upper"] is not None)
                hits += a
                controls += b
                pairs += 1
                diffs[week] += a-b
        assert sum(diffs.values())==hits-controls
        result[arm] = dict(pairs=pairs,hits=hits,controls=controls,scores=dict(diffs),
                           reference=paired.week_reference(list(diffs.values())))
    return result


def evaluate(name,book,broad,market,grid,ref,paid,watches,exe,seat,old):
    run = prior.scope.scoped(prior.runner.evaluate,signals=signals,PREFIX=prior.PREFIX)
    data = run(name,book,broad,market,grid,ref,paid,(watches,old["proof"]),exe,seat)
    kept = {k for k,q in data["proof"].items() if q["keep"]}
    assert len(kept)==old["independent_wicks"]
    assert set(data["selection"]["added"])<=set(old["selection"]["added"])
    full,sel = source.audit.append(book,broad,set(old["observations"]),prior.PREFIX)
    assert sel["added"]==old["selection"]["added"]
    assert len(full["tickets"])>=len(book["tickets"])
    for k,a in data["accounts"].items():
        before = old["accounts"][k]
        assert a["previous"]==before["previous"]
        a["all_confirmations"] = before["end"]
        a["first_effect"] = chain.effect(before,a,set())
    return data


def main(root):
    out = root/"okx26-mac-first-lower.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    assert all(old["sources"][v.name]==o.sha(v) for v in map(Path,[prior.__file__,source.__file__,
               prior.runner.__file__,policy.__file__,c.__file__]))
    engine,broad,market,grid,rates,ref = early.load()
    _,(book,_,other,_,watches) = source.earlier()
    assert (grid==other).all()
    paid = early.payment(broad,market,grid,rates,ref)
    name = early.rec.NAME
    with tempfile.TemporaryDirectory() as directory:
        seat = policy.shadow.seat.build(Path(directory))
        exe = prior.mid.build(Path(directory))
        periods = {name:evaluate(name,book,broad,market,grid,ref,paid,watches,exe,seat,old["periods"][name])}
        result,start = policy.weeks.watch.prior.baseline()
        original = p.archive(source.desk.history.SOURCE,source.desk.history.SHA)
        daily = p.archive(policy.weeks.SOURCE,policy.weeks.SHA)
        gates = p.archive(policy.shadow.SOURCE,policy.shadow.SHA)
        cross = source.audit.cross
        history = p.archive(cross.ROOT/"okx26-mac-first-cross-capital.json.gz",cross.LEDGER)
        for doc in (engine,original,daily,gates,history,old):
            assert all(result[k]==doc[k] for k in ("versions","risk","costs"))
        for name in chain.WINDOWS:
            base,_,broad,market,grid = start(name)
            book = policy.weeks.recover(base,broad,daily["periods"][name]["added"])
            paid = policy.shadow.labels(broad,gates["periods"][name]["full"]["proof"])
            watches = history["periods"][name]["observed"]
            periods[name] = evaluate(name,book,broad,market,grid,original["periods"][name],paid,
                                     watches,exe,seat,old["periods"][name])
    analysis = paired_hits([(r["proof"],old["periods"][k]["observations"]) for k,r in periods.items()
                            if k!="recent"])
    result.update(windows=source.WINDOWS,periods=periods,diagnostic=analysis,
                  shared=source.audit.funds.day.peer.overlap(periods))
    result["inputs"] = old["inputs"]+[SHA]
    result["sources"] = dict(old["sources"])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,paired.__file__])})
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

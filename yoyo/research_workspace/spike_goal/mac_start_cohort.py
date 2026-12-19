"""Separate Mac funding cohort drift from changes in per-trade outcomes.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_start_cohort <directory>
Use historical warmup availability at the earliest study boundary only.
The original OKX26 chart and peer context still have survivorship bias.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import capacity as universe
from . import mac_middle_omit_coin as omit
from . import mac_middle_month as mid
from . import mac_native_traps_capital as prior
from . import observe as o
from . import peers as p


def freeze(first,start):
    """Warmup inequalities depend only on bar presence at or before the cutoff."""
    cut = universe.warm_starts(start)
    assert all(set(v)==cut.keys() for v in first.values()) and max(cut.values())<start
    missing = {s:sorted(k for k,t in cut.items() if v[k]>t) for s,v in first.items()}
    ready = sorted(universe.available(first,start))
    assert ready==sorted(s for s,periods in missing.items() if not periods)
    return dict(start=start,cut=cut,ready=ready,missing={k:v for k,v in missing.items() if v})


def cohort(book,ready):
    groups = omit.partition(book["tickets"])
    removed = {event for s,events in groups.items() if s not in ready for event in events}
    result = {}
    for name in ("tickets","alternative"):
        assert all(t["event"] in groups[t["symbol"]] for t in book[name])
        result[name] = [t for t in book[name] if t["event"] not in removed]
    return result,removed


def evaluate(book,ref,market,grid,ready):
    subset,removed = cohort(book,ready)
    alt = {chain.cap.key(t):t for t in subset["alternative"]}
    groups = dict(chain.cc.groups(subset["tickets"]))
    matched = {t["event"] for t in groups["matched"]}
    assert all({t["event"] for t in groups[key]}==matched for key in ("random1","random2"))
    accounts = {}
    for label,items in groups.items():
        value = chain.fv.value(items,alt,market,grid)
        before = ref[label]
        effect = omit.compare(before,value,removed)
        by_symbol = before["attribution"]["symbol"]
        omitted = {s:v for s,v in by_symbol.items() if s not in ready}
        assert abs(sum(omitted.values())-effect["omitted_net"])<1e-6
        assert all(t["symbol"] in ready for t in items)
        assert value["highest"]<=before["bound"]["peak"]+1e-5
        prior_fields = ("end","candidates","trades","win","components","max_dd")
        accounts[label] = dict(value,effect=effect,omitted=omitted,
                               prior={k:before[k] for k in prior_fields})
    return dict(accounts=accounts,removed=len(removed),paired=chain.study.paired_sample(groups))


def main(root):
    out = root/"okx26-mac-start-cohort.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = prior.baseline()
    day = prior.day
    signal = day.m.five.signal
    feed = p.archive(signal.LATE/"okx26-structure-five.json.gz",signal.FEED)
    original = p.archive(p.REVIEWS,p.INPUTS["reviews"])
    pool = p.archive(day.m.M5,day.pool.LEDGER)
    assert all(v in result["inputs"] for v in (signal.FEED,day.pool.LEDGER))
    assert all(result[k]==pool[k] for k in ("costs","risk","versions"))
    assert all(feed[k]==original[k] for k in ("symbols","first"))
    assert set(feed["symbols"])==feed["first"].keys() and len(feed["symbols"])==26
    eligibility = freeze(feed["first"],min(a for a,_ in chain.WINDOWS.values()))
    ready = set(eligibility["ready"])
    result.update(eligibility=eligibility,context_unchanged=True)
    result["inputs"].append(p.INPUTS["reviews"])
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,prior.__file__,omit.__file__,
        mid.__file__,signal.__file__,universe.__file__,chain.__file__,chain.fv.__file__,chain.study.__file__,
        chain.rc.__file__,chain.cc.__file__,c.__file__])})
    for name in chain.WINDOWS:
        base,ref,broad,market,grid = start(name)
        baseline = evaluate(base,ref,market,grid,ready)
        full = evaluate(broad,pool["periods"][name]["accounts"],market,grid,ready)
        if name=="recent":
            value = baseline["accounts"]["all"]
            baseline["eth"] = next((v for v in value["accepted"] if v["event"]==mid.ETH),None)
        result["periods"][name] = dict(core=baseline,full=full)
        print(name,[round(a["accounts"]["all"]["end"],2) for a in (baseline,full)],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

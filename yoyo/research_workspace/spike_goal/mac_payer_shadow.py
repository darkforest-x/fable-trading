"""Reserve all original Mac seats even for tickets excluded by the payer rule.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_payer_shadow <directory>
The Swift observer receives quotes and last-leg release notifications in time
order. Every portfolio has its own shadow. Only funded orders affect equity.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_prior_payer as payer
from . import mac_seat_at_close as seat
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-prior-payer-okx26-20261219-v1"/"okx26-mac-prior-payer.json.gz"
SHA = "5371e6989982976c14225f6b4dc2d102b3ff84f849d7c7d4a1eb0d239597b1b0"


def reserve(items,eligible,grid,exe):
    """Use each group's own quote and exit times. No payout or eligibility in Swift."""
    rows = seat.messages([dict(t,draw=0) for t in items],set(),grid)
    def replay(events):
        payload = json.dumps(dict(slots=c.SLOTS,events=events),allow_nan=False).encode()
        return json.loads(subprocess.check_output([exe],input=payload))
    flags = replay(rows)
    cut = len(rows)//2
    assert replay(rows[:cut])==flags[:sum(r["kind"] for r in rows[:cut])]
    keys = [r["event"] for r in rows if r["kind"]==1]
    assert len(set(keys))==len(keys)==len(flags)==len(items)
    admitted = {k for k,ok in zip(keys,flags) if ok}
    fund = admitted & eligible
    return admitted,[t for t in items if t["event"] in fund]


def labels(book,proof):
    """Check the original observation, prior to confirmation. Controls inherit the source label."""
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    assert actual.keys()==proof.keys()
    for k,t in actual.items():
        v = proof[k]
        assert (v["symbol"],v["side"],v["signal"])==(t["symbol"],t["side"],t["time"]-o.FIVE)
        at,rate = v["settlement"],v["rate"]
        assert (at==0 and rate is None) or (rate is not None and 0<at<v["signal"])
        assert v["keep"]==(rate is not None and rate*v["side"]>0)
    return {k for k,v in proof.items() if v["keep"]}


def evaluate(book,ref,prior,market,grid,exe):
    eligible = labels(book,prior["proof"])
    excluded = prior["proof"].keys()-eligible
    filtered = payer.source.day.peer.q.pc.subset(book,eligible)
    chain.check_book(filtered,prior["accounts"],market,grid)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    result = {}
    for label,items in chain.cc.groups(book["tickets"]):
        admitted,chosen = reserve(items,eligible,grid,exe)
        original = ref[label]
        assert admitted=={r["event"] for r in original["accepted"]}
        value = chain.fv.value(chosen,alt,market,grid)
        assert not value["skips"] and value["trades"]==len(admitted & eligible)
        delta = payer.omit.compare(original,value,excluded)
        assert not delta["indirect"] and abs(delta["other_lost"])<1e-6
        before = prior["accounts"][label]
        change = chain.effect(before,value,set())
        adverse = chain.cap.downside(items,alt)
        if any(a is not b for a,b in zip(items,adverse)):
            lower,picks = reserve(adverse,eligible,grid,exe)
            stress = c.allocate(picks,market,grid)
            assert not stress["skips"]
            stress = {k:stress[k] for k in ("end","max_dd","trades")}
        else:
            lower,stress = admitted,value["stress"]
        result[label] = dict(value,shadow=sorted(admitted),virtual=sorted(admitted-eligible),
            total=len(items),qualified=sum(t["event"] in eligible for t in items),
            baseline=original["end"],decomposition=delta,payer=before["end"],change=change,
            stress_shadow_changed=sorted(lower^admitted),stress_with_reservation=stress)
    return dict(accounts=result,eligible=sorted(eligible))


def main(root):
    out = root/"okx26-mac-payer-shadow.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = payer.source.prior.baseline()
    day = payer.source.day
    pool = p.archive(day.m.M5,day.pool.LEDGER)
    old = p.archive(SOURCE,SHA)
    assert day.pool.LEDGER in result["inputs"] and payer.SHA in old["inputs"]
    assert all(old[k]==result[k]==pool[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    assert old["sources"][payer.RULE.name]==o.sha(payer.RULE)
    assert old["sources"]["mac_prior_payer.py"]==o.sha(Path(payer.__file__))
    result["inputs"].append(SHA)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,seat.RULE,seat.__file__,
        payer.__file__,payer.omit.__file__,day.peer.q.pc.__file__,chain.__file__,c.__file__])})
    result["swift_version"] = subprocess.check_output(["swiftc","--version"],text=True)
    with tempfile.TemporaryDirectory() as folder:
        exe = seat.build(Path(folder))
        for name in chain.WINDOWS:
            base,ref,broad,market,grid = start(name)
            data = old["periods"][name]
            whole = pool["periods"][name]["accounts"]
            core = evaluate(base,ref,data["core"],market,grid,exe)
            full = evaluate(broad,whole,data["full"],market,grid,exe)
            result["periods"][name] = dict(core=core,full=full)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

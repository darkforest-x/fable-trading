"""Admit a single H1 upper recovery unless both modes trigger at its close.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_upper_alone <directory>
Post-selection. A simultaneous trigger is known before the delayed quote.
The other mode need not become executable, win, or receive any capital.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_middle_swing as prior
from . import mac_recovery_sides as ref
from . import mac_upper_recovery_capital as single
from . import observe as o
from . import peers as p

BASE = p.ROOT/"exp-spike-mac-upper-both-okx26-20261219-v1"
FEED = "ba432cc76b06cdc07499fd705c3df94cd4b94bd723e8d4ef1087ba2937af799a"
LEDGER = "aaee68a73c621eb6be5dabfd97df473624dd626eb14c0da4da58309bd6762798"


def triggers(rows):
    """Only closed M15 observations of a new double-side post-break retest."""
    observed = {}
    for r in rows:
        assert r["arm"]=="V4.2-both" and r["model"]=="M1-D" and r["recovery"] and r["side"]==-1
        assert r["origin"]<r["msb"]<=r["plan_time"]<r["t"]
        if r["plan_time"]+o.QUARTER==r["t"]:
            k = (r["symbol"],r["t"])
            assert k not in observed
            observed[k] = r["event"]
    return observed


def gate(batches,other,ids):
    assert len(batches)==len(other)
    veto,seen = {},set()
    for a,b in zip(batches,other):
        assert all(a[k]==b[k] for k in ("period","week","cutoff","feed_sha","decisions"))
        opposite = triggers(b["rows"])
        for r in a["rows"]:
            k = r["event"]
            if k not in ids or "levels" not in r:
                continue
            assert k not in seen and r["arm"]=="V4.2" and r["model"]=="M1-D" and r["recovery"]
            assert r["plan_time"]+o.QUARTER==r["t"]==r["entry_time"]-o.FIVE
            seen.add(k)
            if q:=opposite.get((r["symbol"],r["t"])):
                veto[k] = dict(signal=r["t"],other=q)
    assert seen==ids
    return veto


def main(root):
    out = root/"okx26-mac-upper-alone.json.gz"
    if out.exists():
        raise FileExistsError(out)
    a = p.archive(ref.BASE/"okx26-mac-upper-recovery.json.gz",ref.FEED)
    b = p.archive(BASE/"okx26-mac-upper-both.json.gz",FEED)
    source = p.archive(ref.BASE/"okx26-mac-upper-recovery-capital.json.gz",ref.PAID)
    both = p.archive(BASE/"okx26-mac-upper-both-capital.json.gz",LEDGER)
    assert b["inputs"][0]==ref.FEED and a["native"]["generated"]==b["native"]["generated"]
    result,start = prior.load()
    assert all(result[k]==source[k]==both[k] for k in ("versions","risk","costs"))
    assert FEED in both["inputs"] and ref.FEED in source["inputs"]
    result["inputs"].extend([ref.FEED,ref.PAID,FEED,LEDGER])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,single.__file__,ref.__file__,
                              prior.__file__,chain.__file__,chain.cc.__file__,chain.fv.__file__,c.__file__])})
    for name in chain.WINDOWS:
        inputs = start(name)
        base,_,_,market,grid = inputs
        book = source["recovery"][name]
        ids = {t["event"] for t in book["tickets"] if not t["draw"]}
        prev = source["periods"][name]
        assert set(prev["added"])=={single.PREFIX+k for k in ids}
        old,_ = prior.half.add.merge(base,book,lambda t:True,prefix=single.PREFIX)
        chain.check_book(old,prev["accounts"],market,grid)
        left,right = [[j for j in feed["batches"] if j["period"]==name] for feed in (a,b)]
        veto = gate(left,right,ids)
        kept = ids-veto.keys()
        data = prior.extension(name,inputs,book,kept,single.PREFIX)
        assert set(data["added"])=={single.PREFIX+k for k in kept}
        terms = {tuple(k) for k in both["periods"][name]["contrast"]["shared"]}
        clocks = {(t["symbol"],t["time"]) for t in book["tickets"] if not t["draw"] and t["event"] in veto}
        data.update(veto=veto,removed_beyond_shared=sorted(clocks-terms),shared_retained=sorted(terms-clocks))
        subset = ref.mac.pc.subset(book,kept)
        alt = {chain.cap.key(t):t for t in subset["alternative"]}
        data["standalone"] = {k:chain.fv.value(ts,alt,market,grid) for k,ts in chain.cc.groups(subset["tickets"])}
        for k,row in data["accounts"].items():
            row["delta_vs_single"] = row["end"]-prev["accounts"][k]["end"]
        result["periods"][name] = data
        print(name,len(ids),len(kept),data["accounts"]["all"]["impact"]["delta"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

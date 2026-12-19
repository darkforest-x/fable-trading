"""Reverse only the direction of the 24h peer vote on complete Mac tickets.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_relative_fade <directory>
Trade sides stay fixed. Winner counts are joined only after all five accounts
are settled and cannot change admission or ranking.
"""
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_relative_day as day
from . import mac_strong_m4 as m
from . import mac_winner_budget as limits
from . import observe as o
from . import peers as p

DAY = p.ROOT/"exp-spike-mac-relative-day-okx26-20261219-v1"/"okx26-mac-relative-day.json.gz"
PRIOR = "dd079eba1e2132e5e1483fcc8458fd86b12d437776f920f7431656fc40b30995"
BUDGET = p.ROOT/"exp-spike-mac-winner-budget-okx26-20261219-v1"/"okx26-mac-winner-budget.json.gz"
DIGEST = "6fb93a939216c6bc2daac3316f73036d2be92a43dec932576bdaec349cbc9018"


def probes(tickets):
    """Send only clock, identity and reversed comparison direction to the vote."""
    return [dict(event=t["event"],i=t["i"],time=t["time"],symbol=t["symbol"],side=-t["side"],draw=0)
            for t in tickets if not t["draw"]]


def check(before,after):
    assert before.keys()==after.keys()
    for k,v in before.items():
        z = after[k]
        assert all(z[h]==v[h] for h in ("own","symbol","signal","others"))
        assert z["side"]==-v["side"] and v["wins"]+z["wins"]<=z["others"]
        assert not (v["keep"] and z["keep"])
        assert z["keep"]==(2*z["wins"]>z["others"])
    return sum(not v["keep"] and not after[k]["keep"] for k,v in before.items())


def recovered(account,prior):
    """Count earlier skips that actually got slots and their realized contribution."""
    assert account["prior_end"]==prior["original"]["end"]
    keys = set(account["impact"]["indirect"])
    group = [r for r in account["accepted"] if r["event"] in keys]
    assert len(keys)==len(group) and abs(sum(r["net"] for r in group)-account["impact"]["freed"])<1.e-6
    return dict(new=len(keys),wins=sum(r["net"]>0 for r in group),net=account["impact"]["freed"],
                needed=prior["counts"]["missed"]["peak"]["minimum"])


def main(root):
    out = root/"okx26-mac-relative-fade.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,source = m.restore(day.LEDGER)
    prior = p.archive(DAY,PRIOR)
    assert result["inputs"]==prior["inputs"]
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,day.__file__,day.RULE,m.__file__,
        day.q.__file__,day.native.__file__,m.five.stats.__file__,day.capacity.__file__,chain.__file__,c.__file__])})
    with tempfile.TemporaryDirectory() as folder:
        exe = day.build(Path(folder))
        for name in chain.WINDOWS:
            book,ref,market,grid = start(name)
            proof,extra = day.vote(name,probes(book["tickets"]),market,grid,source,exe)
            old = prior["periods"][name]
            assert extra==old["extra"]
            neutral = check(old["proof"],proof)
            keep = {k for k,v in proof.items() if v["keep"]}
            trial = day.q.audit(name,book,ref,market,grid,keep)
            cell = m.five.stats.cell(book["tickets"],keep)
            result["periods"][name] = dict(trial,comparison=proof,neutral=neutral,extra=extra,standalone=cell)
    a,b = [result["periods"][k]["comparison"] for k in ("primary","recent")]
    common = {k for k in a.keys()&b.keys() if a[k]["signal"]==b[k]["signal"]}
    assert len(common)==prior["shared"] and all(a[k]==b[k] for k in common)
    result["shared"] = len(common)
    bounds = p.archive(BUDGET,DIGEST)
    assert bounds["hindsight_only"] and bounds["inputs"]==result["inputs"]
    assert bounds["sources"]["mac_winner_budget.py"]==o.sha(Path(limits.__file__))
    result["inputs"].extend([PRIOR,DIGEST])
    for name,doc in result["periods"].items():
        for label,acc in doc["accounts"].items():
            acc["recovery"] = recovered(acc,bounds["periods"][name][label])
        print(name,doc["accounts"]["all"]["recovery"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Attribute queue limitations with FUTURE net signs. Never executable.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_win_sign <directory>
This answers one counterfactual, not the best possible selection. Entering
a small winner can block a much larger one. No event-level labels exported.
"""
from collections import Counter
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_quality as q
from . import observe as o


def positive(items):
    """Use this particular clock's full ex-post net sign, never a sibling clock's PnL."""
    return [t for t in items if t["net_r"]>0]


def utilization(items,accepted,skipped):
    """Summarize future outcome and time in a slot by disposition. No labels leave this step."""
    reason = dict(skipped)
    reason.update({r["event"]:"funded" for r in accepted})
    assert len(reason)==len(items)==len(accepted)+len(skipped)
    cells = {}
    for label,n in Counter(reason.values()).items():
        group = [t for t in items if reason[t["event"]]==label]
        assert n==len(group) and n>0
        hours = sum(t["last"]-t["i"] for t in group)*o.FIVE/3600000
        net = sum(t["net_r"] for t in group)
        assert hours>0 and net>0
        cells[label] = dict(n=n,mean_hours=hours/n,mean_net_r=net/n)
    return cells


def diagnostic(items,prior,market,grid,alt):
    assert len(items)==prior["candidates"]
    known = positive(items)
    account = chain.fv.value(known,alt,market,grid)
    assert account["trades"]==account["win"]
    assert all(account[k]<=prior["bound"][lim]+1.e-5 for k,lim in (("end","end"),("highest","peak")))
    used = utilization(known,account.pop("accepted"),account.pop("skips"))
    return dict(account,utilization=used,original=len(items),causal_end=prior["end"],
                causal_peak=prior["highest"],causal_dd=prior["max_dd"],relaxation=prior["bound"])


def main(root):
    out = root/"okx26-mac-win-sign.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = q.load()
    result.update(hindsight_only=True,training_eligible=False,production_eligible=False)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,q.__file__,chain.fv.__file__])})
    for name in chain.WINDOWS:
        book,ref,market,grid = opening(name)
        alt = {chain.cap.key(t):t for t in book["alternative"]}
        groups = dict(chain.cc.groups(book["tickets"]))
        for label in ("random1","random2"):
            assert {t["event"] for t in groups[label]}=={t["event"] for t in groups["matched"]}
        rows = {k:diagnostic(ts,ref[k],market,grid,alt) for k,ts in groups.items()}
        result["periods"][name] = rows
        a = rows["all"]
        print("FUTURE SIGN ONLY",name,a["original"],a["candidates"],a["trades"],round(a["highest"],2),
              [round(v["end"],2) for v in rows.values()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

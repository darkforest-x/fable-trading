"""Pool the complete fast V3 first-arrival cohort with the local chart account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.local_weekly <directory>
Collapse aliases at entry only. Native cash-flow equality checks are diagnostic.
No outcomes are used to choose the representative of any contract.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import chart_pooled as cp
from . import observe as o


def plan(b):
    aliases = cp.representatives(b["tickets"])
    additions = {t["event"]:t["time"]-o.FIVE for t in b["tickets"]
                 if not t["draw"] and t["event"] not in aliases}
    assert set(aliases.values())<=additions.keys()
    return additions,aliases


def verify_aliases(a,b,aliases,copies):
    local,weekly = [{t["event"]:t for t in book["tickets"] if not t["draw"]} for book in (a,b)]
    for pairs,targets in ((aliases,weekly),(copies,local)):
        for old,key in pairs.items():
            t,u = weekly[old],targets[key]
            assert chain.cc.contract(t)==chain.cc.contract(u)
            assert all(t[k]==u[k] for k in ("i","last","risk","net_r"))
            assert sorted((q["j"],q["net"]) for q in t["legs"])==sorted((q["j"],q["net"]) for q in u["legs"])


def checks(a,b,aliases,record):
    verify_aliases(a,b,aliases,record["copies"])
    groups = [dict(chain.cc.groups(book["tickets"])) for book in (a,b)]
    skipped = aliases.keys()|record["copies"].keys()
    expected = None
    for label,account in record["accounts"].items():
        actual = {t["event"] for t in groups[1][label]}-skipped
        assert len(groups[0][label])+len(actual)==account["candidates"]
        if label=="matched":
            expected = actual
        elif label.startswith("random"):
            assert actual==expected


def main(root):
    out = root/"okx26-local-weekly.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = chain.load(mid.EARLY)
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,mid.__file__])})
    for name in chain.WINDOWS:
        a,b,left,right,market,grid = opening(name)
        parents,aliases = plan(b)
        record = chain.evaluate(name,a,b,left,market,grid,parents)
        checks(a,b,aliases,record)
        record.update(weekly_aliases=aliases,weekly_end=right["all"]["end"])
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

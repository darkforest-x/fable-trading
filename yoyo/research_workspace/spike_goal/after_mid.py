"""Require the earlier independent M1 midpoint fill before the next signal close.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.after_mid <directory>
An occupied symbol remains occupied until the last leg. The information
available from a shadow plan is separate from actual portfolio admissions.
"""
from pathlib import Path
import sys

from . import after_m1 as study
from . import capital as c
from . import observe as o
from . import peers as p

EARLY = "106f6d1de97e826fe14d76bbc83d53b16e99b7db6a23af309d67a26f178627e0"
BASE = p.ROOT/"exp-spike-after-m1-okx26-20261219-v1"/"okx26-after-m1.json.gz"
SHA = "242d5d1d846cd1bfe605d5b0caa9f43552fd36a53d9542006f2e06fed956b8c4"


def release(t,at,grid):
    """Read only exits through the listener's decision close. Prior M1 TP1 is its midpoint."""
    assert t["model"] in ("M1-A","M1-C") and t["side"]==1 and t["time"]<=at
    visible = [leg for leg in t["legs"] if grid[leg["j"]]<=at and leg["key"].endswith("/0")]
    if not visible:
        return None
    leg, = visible
    assert leg["exit_time"]<=grid[leg["j"]]
    if leg["reason"]==4:
        assert abs(t["targets"][0]-leg["exit_price"])<1.e-9
        return int(grid[leg["j"]])
    return None


def filter_paid(a,b,linked,grid):
    original,late = [{t["event"]:t for t in book["tickets"] if not t["draw"]} for book in (a,b)]
    alternate = {t["event"]:t for t in a["alternative"] if not t["draw"]}
    evidence,parents = {},{}
    for k,v in linked.items():
        t,u = original[v],late[k]
        decision = u["time"]-o.FIVE
        assert grid[u["i"]-1]==decision and t["time"]<=decision
        fill = release(t,decision,grid)
        other = release(alternate.get(v,t),decision,grid)
        if fill is not None:
            parents[k] = v
        evidence[k] = dict(parent=v,quote=t["time"],signal=decision,fill=fill,alternate=other,
                           ambiguous=(fill is None)!=(other is None))
    return parents,evidence


def main(root):
    out = root/"okx26-after-mid.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = study.load(EARLY)
    prior = p.archive(BASE,SHA)
    assert prior["inputs"]==result["inputs"]
    result["inputs"].append(SHA)
    result["sources"][Path(__file__).name] = o.sha(Path(__file__))
    for name in study.WINDOWS:
        a,b,left,_,market,grid = opening(name)
        reference = prior["periods"][name]
        links = study.links(a["tickets"],b["tickets"])
        assert links==reference["parents"]
        full,_ = study.extend(a,b,links)
        study.check_book(full,reference["accounts"],market,grid)
        parents,checks = filter_paid(a,b,links,grid)
        record = study.evaluate(name,a,b,left,market,grid,parents)
        for label,v in record["accounts"].items():
            original = reference["accounts"][label]
            v.update(prior_chain=original["end"],change_vs_chain=v["end"]-original["end"])
        paid = {t["event"] for t in record["accounts"]["all"]["accepted"]}
        record.update(evidence=checks,ambiguous=sum(r["ambiguous"] for r in checks.values()),
                      both_funded=sorted(k for k,v in parents.items() if study.PREFIX+k in paid and v in paid))
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

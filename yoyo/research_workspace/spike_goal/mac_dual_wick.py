"""Descriptive geometry of the same M15 wick, before any V3 confirmation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_dual_wick <directory>
An exact exchangeability reference swaps both labels for all coins in each
NY week. It does not correct the selection of wicks crossing both lines.
"""
from collections import Counter
from pathlib import Path
from statistics import median
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_either_middle as union
from . import observe as o
from . import peers as p


def week_reference(scores):
    """Two-sided paired count under label symmetry, with within-week dependence preserved."""
    distribution = {0:1}
    for value in scores:
        nxt = Counter()
        for total,n in distribution.items():
            nxt[total+value] += n
            nxt[total-value] += n
        distribution = nxt
    observed = sum(scores)
    cases = 1<<len(scores)
    assert sum(distribution.values())==cases
    tail = sum(n for v,n in distribution.items() if abs(v)>=abs(observed))
    return dict(weeks=len(scores),nonzero=sum(v!=0 for v in scores),difference=observed,
                tail=str(tail),cases=str(cases),p=tail/cases)


def pair(a,b):
    """Only contemporaneous prices and the box known at M15 open enter the distance."""
    assert all(a[k]==b[k] for k in ("symbol","t","low","previous","week"))
    for r in (a,b):
        assert r["ready"]<=r["t"]-o.QUARTER and r["previous"]>=r["line"]>r["low"]>0
        assert r["line"]==r["bottom"]-.618*(r["upper"]-r["bottom"])
    score = int(a["line"]<b["line"])-int(b["line"]<a["line"])
    return dict(symbol=a["symbol"],t=a["t"],week=a["week"],low=a["low"],score=score,
                single=(a["line"]-a["low"])/a["line"],dual=(b["line"]-b["low"])/b["line"],
                same_box=all(a[k]==b[k] for k in ("bottom","upper")),
                active=[not a["invalidated"],not b["invalidated"]])


def summarize(periods):
    modes,summary = [],{}
    for mode in ("single","dual"):
        values = [r for d in periods for r in d[mode]["watches"].values()]
        index = {(r["t"],r["symbol"]):r for r in values}
        assert len(index)==len(values)
        modes.append(index)
        summary[mode] = dict(n=len(values),median=median((r["line"]-r["low"])/r["line"] for r in values))
    a,b = modes
    shared = [pair(a[k],b[k]) for k in sorted(a.keys()&b.keys())]
    distinct = [r for r in shared if r["score"]]
    scores = Counter()
    for r in shared:
        scores[r["week"]] += r["score"]
    for mode in summary:
        summary[mode]["paired"] = median(r[mode] for r in shared) if shared else None
        summary[mode]["different"] = median(r[mode] for r in distinct) if distinct else None
    counts = Counter(r["score"] for r in shared)
    assert counts[1]-counts[-1]==sum(scores.values())
    return dict(summary=summary,rows=shared,single_closer=counts[1],dual_closer=counts[-1],equal=counts[0],
                same_box=sum(r["same_box"] for r in shared),both_active=sum(all(r["active"]) for r in shared),
                week_scores=dict(scores),symmetry=week_reference(list(scores.values())))


def main(root):
    path = root/"okx26-mac-dual-wick.json.gz"
    if path.exists():
        raise FileExistsError(path)
    prior = p.archive(union.SOURCE,union.DIGEST)
    assert prior["sources"]["mac_dual_middle_capital.py"]==o.sha(Path(union.dual.__file__))
    assert {k:tuple(v) for k,v in prior["windows"].items()}==chain.WINDOWS
    data = prior["periods"]
    disjoint = [data[k] for k in chain.WINDOWS if k!="recent"]
    result = dict(inputs=[union.DIGEST],windows=chain.WINDOWS,geometry_only=True,
                  sources={f.name:o.sha(f) for f in map(Path,[__file__,union.__file__,union.dual.__file__,
                           chain.__file__,c.__file__,o.__file__])},
                  periods={k:summarize([data[k]]) for k in chain.WINDOWS},combined=summarize(disjoint))
    for k,r in [*result["periods"].items(),("combined",result["combined"])]:
        print(k,len(r["rows"]),r["equal"],r["single_closer"],r["dual_closer"],r["symmetry"]["p"])
    with path.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

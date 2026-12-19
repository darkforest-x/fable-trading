"""Exact conditional omission reference on four closed, disjoint halves.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_coin_placebo <directory>
Enumerate a null assignment on frozen, independently reset account receipts.
No ranking or trading parameter is fit. The product is a comparison score,
not a single live equity path or a new backtest. Store no winning assignments.
"""
from itertools import product
from math import isclose,prod
from pathlib import Path
from statistics import median
import sys

from . import capital as c
from . import mac_watch_coin as prior
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-watch-coin-okx26-20261219-v1"/"okx26-mac-watch-coin.json.gz"
SHA = "b839aae2f8e2a8a41a67e18f433edfd578fe6d0b5bcf4239781f8ed5b429c827"
ARMS = ("all","matched","random1","random2")


def include(row,net,arm,loss_only):
    """Only labels funded earlier are eligible. Missing current labels retain baseline."""
    labels = sorted(k for k,x in net.items() if not loss_only or x<0)
    selected = row["choice"]["symbol"]
    assert selected in labels and selected==min(net,key=lambda k:(net[k],k))
    def factor(group):
        return group[arm]["end"]/c.CAPITAL
    values = [factor(row["cases"].get(k,row["base"])) for k in labels]
    choice = factor(row["chronological"])
    assert choice==values[labels.index(selected)] and min(values)>0
    return dict(selected=choice,base=factor(row["base"]),values=values,n=len(labels),
                inactive=sum(k not in row["cases"] for k in labels))


def reference(cells):
    """Independent uniform labels conditional on each observed preceding half."""
    assert cells
    observed = prod(c["selected"] for c in cells)
    base = prod(c["base"] for c in cells)
    values = [prod(items) for items in product(*(c["values"] for c in cells))]
    assert len(values)==prod(c["n"] for c in cells)
    tied = sum(isclose(v,observed,rel_tol=1.e-12) for v in values)
    better = sum(v>observed and not isclose(v,observed,rel_tol=1.e-12) for v in values)
    assert tied>=1
    return dict(n=len(values),higher=better,tied=tied,at_least=(better+tied)/len(values),
                score=observed,baseline=base,median=median(values),ratio=observed/base,
                best=max(values),worst=min(values))


def compare(names,rows):
    records = {}
    for arm in ARMS:
        cells = [include(rows[k],rows[rows[k]["choice"]["previous"]]["contributions"],arm,False)
                 for k in names]
        negative = [include(rows[k],rows[rows[k]["choice"]["previous"]]["contributions"],arm,True)
                    for k in names]
        records[arm] = dict(funded=reference(cells),loss_only=reference(negative),
                            counts=[c["n"] for c in cells],loss_counts=[c["n"] for c in negative],
                            inactive=[c["inactive"] for c in cells],
                            without={k:reference(cells[:i]+cells[i+1:]) for i,k in enumerate(names)})
    return records


def main(root):
    out = root/"okx26-mac-coin-placebo.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    assert old["sources"]["mac_watch_coin.py"]==o.sha(Path(prior.__file__))
    assert old["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP]
    windows = {k:tuple(v) for k,v in old["windows"].items()}
    assert windows==prior.source.WINDOWS
    rows = old["periods"]
    ordered = sorted((v[0],v[1],k) for k,v in windows.items() if k!="recent")
    closed,names = {},[]
    for start,end,k in ordered:
        row = rows[k]
        pick = prior.pick(start,closed)
        assert pick==row["choice"]
        if pick is not None:
            assert pick["closed"]==start
            names.append(k)
        closed[k] = (end,row["contributions"])
    assert len(names)==4 and "recent" not in names
    data = {k:old[k] for k in ("versions","risk","costs","windows")}
    data.update(inputs=[SHA],names=names,conditional_reference_only=True,results=compare(names,rows),
                sources={v.name:o.sha(v) for v in map(Path,[__file__,prior.__file__,c.__file__])})
    for k,r in data["results"].items():
        print(k,r["funded"],r["loss_only"]["at_least"],flush=True)
    with out.open("xb") as f:
        f.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

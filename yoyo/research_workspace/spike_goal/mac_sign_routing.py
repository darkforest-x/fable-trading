"""Retrospective routing limits conditional on perfect isolated net signs.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_sign_routing <directory>
No data-dependent output here may become an eligibility signal. Each clock
gets its own future signs. All results are anonymous aggregate diagnostics.
"""
from pathlib import Path
import sys

import numpy as np

from . import after_m1 as chain
from . import capital as c
from . import mac_all_spares as extra
from . import mac_priority_bound as order
from . import mac_win_sign as future
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-backward-capacity-okx26-20261219-v1"/"okx26-mac-backward-capacity.json.gz"
SHA = "cd5201d13587451cf4b095412e5d8ad5ccb23bcb572f3d67f127aa78f767f81d"
early = extra.early


def route(items,paths):
    marks,sizes = zip(*(paths[t["event"]] for t in items))
    value = order.solve(items,marks,sizes)
    assert not value["relaxations"]
    return value


def deferrals(items,paths,whole):
    """Upper bound on terminal value if only k flat blocks can decline compatible winners.

    Forced blocks use exact signed marks with arbitrary same-time ordering. For
    unrestricted blocks clip negative returns to zero, including entry costs.
    Thus all simultaneous entries use the same upper sizing base regardless of
    order. The relaxed optional optimizer can select any feasible subset.
    No block's transient peak is compounded across the expiry boundary.
    """
    factors = []
    for _,block in early.access.blocks(items):
        mandatory = route(block,paths)["end"]/c.CAPITAL
        positive = {t["event"]:np.maximum(0.,paths[t["event"]][0])+1.e-12 for t in block}
        assert all(p[0]==1.e-12 for p in positive.values())
        upper = chain.mk.compute(block,positive)["end"]/c.CAPITAL
        assert 0<mandatory<=upper+1.e-8
        factors.append((mandatory,upper))
    curve = extra.necessary(factors)
    extra.exact.cost.check(curve["maxima"][0],whole["end"])
    return dict(curve,blocks=len(factors))


def measure(items,alt,ref,market,grid,actual):
    summary = early.summary(chain.fv.value(items,alt,market,grid))
    assert all(ref[k]==v for k,v in summary.items())
    positive = future.positive(items)
    record = chain.fv.value(positive,alt,market,grid)
    assert record["trades"]==record["win"] and record["trades"]>0
    use = future.utilization(positive,record["accepted"],record["skips"])
    assert sum(v["n"] for v in use.values())==len(positive)
    paths = {t["event"]:(order.hull.signed(t,market,grid),order.exposure(t,market)) for t in positive}
    assert len(paths)==len(positive)
    best = route(positive,paths)
    assert best["end"]>=record["end"]-1.e-5 and best["peak"]>=record["highest"]-1.e-5
    result = dict(baseline=summary,perfect_sign=early.summary(record),disposition=use,forced_best_order=best)
    if actual:
        result["optional_blocks_upper"] = deferrals(positive,paths,best)
    return result


def evaluate(name,book,ref,market,grid):
    groups = dict(chain.cc.groups(book["tickets"]))
    early.paired(groups)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    out = {k:measure(items,alt,ref[k],market,grid,k in ("all","matched")) for k,items in groups.items()}
    a = out["all"]
    print(name,a["perfect_sign"]["candidates"],a["perfect_sign"]["trades"],round(a["perfect_sign"]["end"],2),
          round(a["forced_best_order"]["end"],2),round(a["forced_best_order"]["peak"],2),
          a["optional_blocks_upper"]["minimum"],flush=True)
    return out


def main(root):
    out = root/"okx26-mac-sign-routing.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(SOURCE,SHA)
    engine,book,market,grid,_,_ = early.load()
    result,start,_ = order.m.restore(order.pool.LEDGER)
    assert all(engine[k]==old[k]==result[k] for k in ("versions","risk","costs"))
    assert old["sources"]["mac_backward_capacity.py"]==o.sha(Path(early.__file__))
    ref = {k:v["chronological"]["pool"] for k,v in old["accounts"].items()}
    name = early.rec.NAME
    periods = {name:evaluate(name,book,ref,market,grid)}
    for name in chain.WINDOWS:
        periods[name] = evaluate(name,*start(name))
    result.update(windows=extra.source.WINDOWS,periods=periods,hindsight_only=True,
                  training_eligible=False,production_eligible=False,target=extra.TARGET)
    result["inputs"].extend([SHA,early.SHA,early.VERIFIED,*engine["inputs"]])
    files = [__file__,extra.__file__,early.__file__,early.access.__file__,future.__file__,order.__file__,
             order.hull.__file__,order.hull.e.__file__,extra.exact.cost.__file__,chain.__file__,
             chain.mk.__file__,chain.mk.oc.__file__,chain.cc.__file__,chain.fv.__file__,chain.cap.__file__,c.__file__]
    result["sources"].update({v.name:o.sha(v) for v in map(Path,files)})
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

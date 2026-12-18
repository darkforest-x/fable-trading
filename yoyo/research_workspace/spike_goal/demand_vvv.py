"""Stress the prior VVV exposure at fixed receipts, including control rerouting.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.demand_vvv <directory>
The omitted name comes from an earlier historical attribution. These are
post hoc diagnostics, not a new universe rule or a forward confirmation.
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_warning as w
from . import confirmation_capital as cc
from . import demand_ablation as d
from . import four_concentration as co
from . import peers as p
from . import reclaim as x

OMISSION = Path("experiments/active/exp-spike-demand-ablation-okx26-20261219-v1/okx26-demand-ablation.json.gz")
DIGEST = "d6d99c4e3b1ebf08c7f63527fc2cf36e71bd5d75d21364fab7ee3ce1109ffeb7"


def policies(rows):
    v3 = w.eligible([t for t in rows if t["event"].startswith("V3/")])
    return dict(demand=v3,omission=d.omit(v3))


def main(root):
    out = root/"okx26-demand-vvv.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,demand,old,fees,rolling = d.load()
    omission = p.archive(OMISSION,DIGEST)
    assert all(result[k]==omission[k] for k in ("versions","inputs","risk","costs"))
    result["inputs"].append(DIGEST)
    result["omitted"] = co.OMITTED
    for name in x.WINDOWS:
        record = demand["4H"]["periods"][name]
        book,market,grid,alt = d.combined(name,old["4H"][name],record,fees,rolling)
        baseline = dict(demand={k:r["V3"] for k,r in record["groups"].items()},
                        omission=omission["periods"][name]["4H"]["V3"])
        for policy,items in policies(book["tickets"]).items():
            data = {}
            for label,rows in cc.groups(items):
                left = {r["event"] for r in rows if r["symbol"]!=co.OMITTED}
                if label=="matched":
                    matched = left
                if label.startswith("random"):
                    assert left==matched
                data[label] = co.stress(rows,alt,market,grid,baseline[policy][label])
            result["periods"].setdefault(name,{})[policy] = data
            r = data["all"]
            print(name,policy,r["trades"],round(r["max_dd"]*100,2),round(r["removed_contribution"],2),
                  round(r["reallocation"],2),[round(v["end"],2) for v in data.values()],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

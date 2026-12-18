"""Revalue the 15m warning-only ledger with post-break M4-A Demand entries.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_demand_capital <directory>
"""
from pathlib import Path
import sys

from . import chart_btc_capital as bc
from . import chart_capacity as mk
from . import chart_cloud as cf
from . import chart_leaders as lr
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import four_demand_capital as a
from . import monday_reclaim_capital as mc
from . import peers as p
from . import reclaim as x

FEED = "6139c6fa3d76fca2bfec01cea1afd53f4dd197c8eb41bd35236553efdebd68c3"


def align(groups):
    return {arm:{label:g[arm]["account"] for label,g in groups.items()} for arm in chart.ARMS}


def main(root):
    out = root/"okx26-chart-demand-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-chart-demand.json.gz",FEED)
    assert feed["input"]==[cm.FEED,bc.FEED]
    old = p.archive(cf.BASE/"okx26-chart-monday-capital.json.gz",cf.CAPITAL)
    extra = p.archive(mk.BASE/"okx26-chart-btc-capital.json.gz",mk.BTC)
    warning = p.archive(lr.WARNING,lr.DIGEST)
    previous = {n:mc.joined(old["periods"][n],extra["periods"][n]["increment"]) for n in x.WINDOWS}
    reference = {n:align(warning["periods"][n]) for n in x.WINDOWS}
    inputs = [FEED,cf.CAPITAL,mk.BTC,lr.DIGEST]
    a.save(out,*a.run(root,feed,inputs,[old,extra],previous,reference,__file__))


if __name__=="__main__":
    main(Path(sys.argv[1]))

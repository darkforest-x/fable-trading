"""Post hoc concentration stress for the original four-hour V3 receipts only.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.four_concentration <directory>
The omitted symbol is known from the reported recent outcome. This diagnostic
does not select a rule for future trading and is not an out-of-sample result.
"""
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import chart_btc_capital as bc
from . import chart_capacity as mk
from . import chart_warning as w
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import four_range as fr
from . import four_retest as f
from . import four_retest_capital as fc
from . import four_warning as fw
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

WARNING = p.ROOT/"exp-spike-four-warning-okx26-20261219-v1"/"okx26-four-warning.json.gz"
DIGEST = "35025be5a59b71de7f4f43f862ba4b4880bea3d4e0b8583b56d87901649535ec"
OMITTED = "VVV-USDT-SWAP"


def stress(items,alt,market,grid,reference):
    before = fv.value(items,alt,market,grid)
    assert all(before[k]==reference[k] for k in before)
    kept = [t for t in items if t["symbol"]!=OMITTED]
    after = fv.value(kept,alt,market,grid)
    source = reference["attribution"]["symbol"].get(OMITTED,0.)
    change = rc.delta(before,after,set())
    assert not any(OMITTED in t["event"].split("/") for t in after["accepted"])
    return dict(after,prior_end=before["end"],removed_contribution=source,reallocation=change["delta"]+source,
                delta=change,attribution=fw.attribution(after,kept,grid))


def main(root):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-four-concentration.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = p.archive(WARNING,DIGEST)
    recent = prior["periods"]["recent"]["retest"]["V3"]["all"]["attribution"]["symbol"]
    assert max(recent,key=recent.get)==OMITTED
    original = p.archive(f.BASE/"okx26-four-hour-capital.json.gz",fc.ORIGINAL)
    early = p.archive(fr.BASE/"okx26-four-retest-capital.json.gz",fr.LEDGER)
    btc = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    _,_,rolling,_,_,fees = rc.load()
    bc.attach(btc,fees,rolling)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    result = dict(inputs=[DIGEST,*prior["inputs"]],versions=versions,omitted=OMITTED,
                  risk=original["risk"],costs=original["costs"],periods={})
    for clock,ledger in (("four",original),("retest",early)):
        assert ledger["engine"]["versions"]==versions==prior["versions"]
        assert ledger["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
        assert ledger["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and ledger["costs"]==[c.MAKER,c.TAKER,c.SLIP]
        for name in x.WINDOWS:
            book = ledger["periods"][name]
            market,grid = (uc.marks(book,rolling) if name=="recent" else
                           dc.market_for(name,book["instruments"],fees))
            alt = {cap.key(t):t for t in book["alternative"]}
            items = w.eligible([t for t in book["tickets"] if t["event"].startswith("V3/")])
            base = prior["periods"][name][clock]["V3"]
            data = {k:stress(ts,alt,market,grid,base[k]) for k,ts in cc.groups(items)}
            result["periods"].setdefault(name,{})[clock] = data
            a = data["all"]
            print(clock,name,a["trades"],round(a["prior_end"],2),round(a["removed_contribution"],2),
                  round(a["reallocation"],2),round(a["max_dd"]*100,2),[round(v["end"],2) for v in data.values()])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

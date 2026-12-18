"""Return M2-D to the desk's existing avoidance-only role on the 15m ledger.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_warning <directory>
Use native fill receipts and frozen paired draws. No outcome is consulted when
deciding whether to drop an event. The union is a capacity check only.
"""
from pathlib import Path
import platform
import sys

import numpy as np
import pandas as pd

from . import capital as c
from . import chart_btc_capital as bc
from . import chart_capacity as mk
from . import chart_cloud as cf
from . import chart_quarter as chart
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import monday_reclaim_capital as mc
from . import observe as o
from . import opposing_cloud as fv
from . import peers as p
from . import radar_capital as cap
from . import recent_capital as uc
from . import reclaim as x
from . import reclaim_capital as rc

UPPER = p.ROOT/"exp-spike-chart-capacity-okx26-20261219-v1"/"okx26-chart-capacity.json.gz"
DIGEST = "6bc29b7a4cd0c91a885b74e21ff2b3296ab47255fcb5cb8c49395bd95f759097"


def eligible(items):
    return [t for t in items if t["model"]!="M2-D"]


def period(name,old,added,fees,rolling,limits):
    book = mc.joined(old,added["increment"])
    market,grid = (uc.marks(book,rolling) if name=="recent" else
                   dc.market_for(name,book["instruments"],fees))
    alt = {cap.key(t):t for t in book["alternative"]}
    groups = dict(cc.groups(book["tickets"]))
    matched = {t["event"] for t in eligible(groups["matched"])}
    assert all(matched=={t["event"] for t in eligible(groups[label])} for label in ("random1","random2"))
    result = {}
    for label,items in groups.items():
        kept = eligible(items)
        paths = {t["event"]:mk.fractions(t,market,grid) for t in kept}
        assert len(paths)==len(kept)
        summary = {}
        for arm in (*chart.ARMS,"union"):
            original = [t for t in items if arm=="union" or t["event"].startswith(arm+"/")]
            retained = eligible(original)
            baseline = limits[label]["groups"][arm]
            assert len(original)==baseline["n"]
            bound = mk.compute(retained,paths)
            assert bound["end"]<=baseline["end"]+1e-5 and bound["peak"]<=baseline["peak"]+1e-5
            entry = dict(ceiling=bound,dropped=len(original)-len(retained),prior_peak=baseline["peak"])
            if arm!="union":
                reference = added["accounts"][arm][label]["after"]
                assert reference==fv.value(original,alt,market,grid)
                now = fv.value(retained,alt,market,grid)
                assert now["end"]<=bound["end"] and now["highest"]<=bound["peak"]
                change = rc.delta(reference,now,set())
                entry.update(account=now,change=change,prior_end=reference["end"])
                if not entry["dropped"]:
                    assert now==reference
            elif label=="all":
                entry.update(mk.weeks(retained,paths,grid,bound))
            summary[arm] = entry
        result[label] = summary
        print(name,label,[(k,v["dropped"],round(v.get("account",{}).get("end",0.),2),
                            round(v["ceiling"]["peak"],2)) for k,v in summary.items()],flush=True)
    return result


def main(root):
    import nautilus_trader
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-chart-warning.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(cf.BASE/"okx26-chart-monday-capital.json.gz",cf.CAPITAL)
    extra = p.archive(mk.BASE/"okx26-chart-btc-capital.json.gz",mk.BTC)
    feed = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    limits = p.archive(UPPER,DIGEST)
    _,_,rolling,_,_,fees = rc.load()
    bc.attach(feed,fees,rolling)
    versions = [platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    assert versions==limits["versions"]
    for ledger in (old,extra):
        assert ledger["engine"]["versions"]==versions
        assert ledger["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
        assert ledger["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and ledger["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    result = dict(inputs=[DIGEST,*limits["inputs"]],versions=versions,risk=old["risk"],costs=old["costs"],periods={})
    for name in x.WINDOWS:
        result["periods"][name] = period(name,old["periods"][name],extra["periods"][name],
                                         fees,rolling,limits["periods"][name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

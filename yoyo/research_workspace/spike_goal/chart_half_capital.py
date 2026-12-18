"""Value existing Mac chart presets with one fixed 15m warning-only comparator.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_half_capital <directory> <feed SHA-256>
Use the existing native adapter, five-minute price marks and paired controls.
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_leaders as lr
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import confirmation_capital as cc
from . import four_hour_capital as h
from . import local_boxes_capital as lb
from . import observe as o
from . import peers as p


def attach(b,baseline):
    rows = [t for t in b["tickets"] if not t["draw"]]
    assert all(t["model"]!="M2-D" for t in rows)
    assert len(rows)==len({t["event"] for t in rows})
    for label,tickets in cc.groups(b["tickets"]):
        if label=="matched":
            matched = {t["event"] for t in tickets}
        if label.startswith("random"):
            assert matched=={t["event"] for t in tickets}
        assert sum(b["accounts"][arm][label]["candidates"] for arm in chart.ARMS)==len(tickets)
        for arm in chart.ARMS:
            ref = baseline[label][arm]["account"]
            acct = b["accounts"][arm][label]
            acct["before_warning_15m"] = acct.pop("prior")
            acct["prior"] = {k:ref[k] for k in ("candidates","trades","end","max_dd","highest")}
            if label=="all":
                print(arm,acct["candidates"],acct["trades"],acct["win"],round(100*acct["max_dd"],2),
                      [round(v["end"],2) for v in b["accounts"][arm].values()],
                      round(acct["prior"]["end"],2),round(b["limits"][label][arm]["peak"],2),flush=True)


def run(root,digest,*,slug="chart-half",period="m30"):
    out = root/f"okx26-{slug}-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/f"okx26-{slug}.json.gz",digest)
    assert feed["period"]==period and feed["input"]==cm.FEED
    old = p.archive(lr.WARNING,lr.DIGEST)
    eligible,excluded = lb.executable(feed)
    print("Excluded",excluded,flush=True)
    result,caches = h.run(root,eligible,digest,__file__)
    result.update(period=period,excluded=excluded,reference=lr.DIGEST,eligibility=o.sha(Path(lb.__file__)))
    for name,b in result["periods"].items():
        print(name,flush=True)
        attach(b,old["periods"][name])
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    run(Path(sys.argv[1]),sys.argv[2])

"""Compare the unpinned Mac 30m retest routing against the auxiliary observer.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.chart_mac_half_capital <directory> <feed sha> <aux capital sha>
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_mac_half as m
from . import chart_quarter as chart
from . import confirmation_capital as cc
from . import four_hour_capital as h
from . import local_boxes_capital as lb
from . import observe as o
from . import peers as p


def compare(a,b):
    result = {}
    for arm in chart.ARMS:
        left,right = [{t["event"]:cc.contract(t) for t in book["tickets"]
                       if not t["draw"] and t["event"].startswith(arm+"/")} for book in (a,b)]
        same = {e for e in left.keys()&right.keys() if left[e]==right[e]}
        assert same<=set(b["reused"])
        result[arm] = dict(unchanged=len(same),modified=sorted((left.keys()&right.keys())-same),
                           removed=sorted(left.keys()-right.keys()),added=sorted(right.keys()-left.keys()))
        if arm=="V3":
            assert left==right
            for label,account in b["accounts"][arm].items():
                prior = a["accounts"][arm][label]
                assert all(prior[k]==account[k] for k in ("accepted","end","max_dd","highest","skips","stress"))
        assert all(t["model"]!="M2-D" for t in b["tickets"])
    return result


def run(root,digest,reference):
    out = root/"okx26-chart-mac-half-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(root/"okx26-chart-mac-half.json.gz",digest)
    assert feed["period"]=="m30" and feed["auxiliary"]==m.AUX
    original = p.archive(m.BASE/"okx26-chart-half-capital.json.gz",reference)
    assert original["period"]=="m30" and original["engine"]["inputs"][0]==m.AUX
    eligible,excluded = lb.executable(feed)
    result,caches = h.run(root,eligible,digest,__file__,previous=original,previous_hash=reference)
    result.update(period=feed["period"],excluded=excluded,reference=reference,routing=feed["routing"],
                  eligibility=o.sha(Path(lb.__file__)))
    for name,b in result["periods"].items():
        b["differences"] = compare(original["periods"][name],b)
        for arm in chart.ARMS:
            v = b["accounts"][arm]
            r = v["all"]
            print(name,arm,r["candidates"],r["trades"],r["win"],round(100*r["max_dd"],2),
                  [round(t["end"],2) for t in v.values()],round(r["prior"]["end"],2),
                  round(b["limits"]["all"][arm]["peak"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    run(Path(sys.argv[1]),sys.argv[2],sys.argv[3])

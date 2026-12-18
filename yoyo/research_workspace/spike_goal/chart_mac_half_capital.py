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

PARTIAL = {"four_hour_capital.py":"e5f918b7558de993c5a33ee8b785bc902d6d23b0a74f64de6354017393534079",
           "chart_mac_half_capital.py":"26aeb2861e5e7bccd79b1979918af5a2132f42448d748a989e50ddd32768fdf3"}


def priority_view(book,rows):
    """Attach the newly observed score to donor receipts before matching terms.

    The native adapter still verifies the entire economic contract before
    reuse. Scores only affect account priority. Preserve donor accounts.
    """
    current = {r["event"]:r for r in rows}
    changed = {}
    def apply(t):
        r = current.get(t["event"])
        if r is None or r["score"]==t["score"]:
            return t
        assert r["arm"]!="V3" and r["model"]==t["model"]
        if not t["draw"]:
            changed[t["event"]] = [t["score"],r["score"]]
        return dict(t,score=r["score"])
    view = dict(book,tickets=[apply(t) for t in book["tickets"]],
                alternative=[apply(t) for t in book["alternative"]])
    return view,changed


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
    views,changes = {},{}
    for name,book in original["periods"].items():
        rows = [r for b in eligible["batches"] if b["period"]==name for r in b["rows"]]
        views[name],changes[name] = priority_view(book,rows)
    result,caches = h.run(root,eligible,digest,__file__,previous=dict(original,periods=views),
                          previous_hash=reference,partial_sources=PARTIAL)
    result.update(period=feed["period"],excluded=excluded,reference=reference,routing=feed["routing"],
                  eligibility=o.sha(Path(lb.__file__)))
    for name,b in result["periods"].items():
        b["differences"] = compare(original["periods"][name],b)
        seen = {r["event"]:r["score"] for block in eligible["batches"]
                if block["period"]==name for r in block["rows"]}
        assert all(t["score"]==seen[t["event"]] for k in ("tickets","alternative") for t in b[k])
        b["score_changes"] = changes[name]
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

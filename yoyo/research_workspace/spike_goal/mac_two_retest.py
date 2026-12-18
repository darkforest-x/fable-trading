"""Expose only a pending H2 setup's first closed-quarter retest in the research bridge.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_two_retest <directory>
"""
from collections import Counter
from pathlib import Path
import sys

from . import capital as c
from . import four_retest as f
from . import mac_two_hour as two
from . import observe as o
from . import peers as p

BASE = p.ROOT/"exp-spike-mac-two-hour-okx26-20261219-v1"
FEED = "8de3fc419a96a6fa73346b82ca51bdc3a72e141a5b9616ac9c4b8bd8680cefb3"


def source():
    return two.source(f.source)


def checked(r):
    f.chart.check(r)
    assert r["model"].startswith("M1-") and r["t"]%two.STEP
    assert r["plan_time"]+o.QUARTER==r["t"] and r["close"]==r["reference"]
    assert r["msb"]<=r["t"]//two.STEP*two.STEP and r["origin"]%two.STEP==0


def scan(exe,fw,symbols,b,short=False):
    result = two.scan(exe,fw,symbols,b,short)
    at = b["prefix_check" if short else "cutoff"]
    assert result["rows"]==[f.trim(t) for t in b["rows"] if t["t"]<=at]
    if not short:
        assert all(result[k]==b[k] for k in ("verified_pairs","two_sha","evaluated","decisions"))
    for r in result["early"]:
        checked(r)
        assert b["start"]+(0 if b.get("monday") else p.DAY)<r["t"]<=at
        assert not (b.get("monday") and r["arm"]=="V3")
    rows = sorted(result["rows"]+result["early"],key=lambda r:(r["t"],r["event"]))
    return dict(rows=rows,decisions=result["decisions"],evaluated=result["evaluated"])


def change(before,after):
    assert before.keys()<=after.keys()
    delta = {}
    for event,r in after.items():
        prior = before.get(event)
        if prior==r:
            continue
        checked(r)
        assert prior is None or r["t"]<prior["t"]
        delta[event] = dict(former=prior and prior["t"],now=r["t"],
                            previous=prior and prior.get("skip","eligible"),outcome=r.get("skip","eligible"))
    return delta


def main(root):
    out = root/"okx26-mac-two-retest.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(BASE/"okx26-mac-two-hour.json.gz",FEED)
    assert old["chart_tab"]==o.sha(two.mac.TAB) and old["native"]["engines"]==two.radar.ENGINES
    data = two.h.extract(old,*o.load_adapter(),bridge_source=source,scan_fn=scan,transform=two.radar.retest_clock)
    assert all(old["validation"][k]==data["validation"][k] for k in ("inputs","clips","decisions","evaluated"))
    unique = {b["feed_sha"]:b for b in data["batches"]}
    data["validation"]["early"] = sum(bool(r["t"]%two.STEP) for b in unique.values() for r in b["rows"])
    data.update(input=FEED,period="2H",changes={},sources={v.name:o.sha(v) for v in map(Path,
                [__file__,two.__file__,f.__file__,two.h.__file__,two.radar.__file__])})
    for name in f.x.WINDOWS:
        revised = change(f.depth.index(old["batches"],name),f.depth.index(data["batches"],name))
        data["changes"][name] = revised
        print(name,Counter((v["previous"],v["outcome"]) for v in revised.values()),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Recover the early desktop H4 structural branches with the frozen retest bridge.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_four_structures <directory>
H4 has its own structural chart and M15 pending-retest clock. V3 is a
read-only control here. Never mix the old local M15 dual rows into this feed.
"""
from collections import Counter
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile

from . import capital as c
from . import early_history as history
from . import early_week as early
from . import mac_add_half as runner
from . import observe as o
from . import peers as p
from . import radar

four = history.four
LATE = p.ROOT/"exp-spike-four-retest-okx26-20261219-v1"
ARMS = ("V4.2","V4.2-both")


def scan(exe,fw,symbols,b,cut):
    raw,expires,n = radar.payload(fw,symbols,b,cut)
    args = [exe]
    if b.get("monday"):
        raw = history.mon.strip_prices(raw)
        args.append("--monday")
    assert expires==b["expires"] and n==len(symbols)-len(b["missing"])
    assert hashlib.sha256(raw).hexdigest()==b["feed_sha" if cut==b["cutoff"] else "clip_sha"]
    result = json.loads(subprocess.check_output(args,input=raw))
    assert result["decisions"]==n*len(four.h.window(b,cut))
    for r in result["rows"]:
        history.chart.check(r)
        assert r["t"]%four.h.STEP==0 and r["origin"]%four.h.STEP==0
    for r in result["early"]:
        four.checked(r)
    rows = sorted(result["rows"]+result["early"],key=lambda r:(r["t"],r["event"]))
    start = b["start"]+(0 if b.get("monday") else p.DAY)
    assert all(start<r["t"]<=cut and not (r["arm"]=="V3" and b.get("monday")) for r in rows)
    return rows,result["decisions"]


def weekly_only(rows):
    return [r for r in rows if r["arm"]=="V3"]


def collect(exe,fw,symbols,b):
    rows,total = scan(exe,fw,symbols,b,b["cutoff"])
    assert total==b["counts"][1]
    assert weekly_only(rows)==[four.trim(t) for t in weekly_only(b["rows"])]
    result = {k:b[k] for k in runner.META if k in b}
    if at:=b.get("prefix_check"):
        prefix,_ = scan(exe,fw,symbols,b,at)
        assert prefix==[r for r in rows if r["t"]<=at]
        result["clipped"] = len(prefix)
    return dict(result,rows=rows,decisions=total)


def verify(old,new):
    """Exact V3 decisions, skips and delayed prices must match on every source packet."""
    assert len(old)==len(new)
    for a,b in zip(old,new):
        assert a["feed_sha"]==b["feed_sha"] and a["period"]==b["period"]
        assert weekly_only(a["rows"])==weekly_only(b["rows"])
    return sum(len(weekly_only(b["rows"])) for b in old)


def main(root):
    out = root/"okx26-mac-four-structures.json.gz"
    if out.exists():
        raise FileExistsError(out)
    first = p.archive(early.EARLY/"okx26-early-history.json.gz",early.SOURCE)
    last = p.archive(LATE/"okx26-four-retest.json.gz",history.fc.FEED)
    assert first["native"][1]==last["native"] and last["native"]["engines"]==radar.ENGINES
    assert all(first[k]==last[k] for k in ("symbols","first","minimum_stop"))
    build,fw,paper = o.load_adapter()
    assert first["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert {k:tuple(v) for k,v in first["windows"].items()}==history.WINDOWS
    data = {k:first[k] for k in ("windows","minimum_stop","first","symbols")}
    data.update(inputs=[early.SOURCE,history.fc.FEED],batches=[],period="4H",native=last["native"],
                sources={v.name:o.sha(v) for v in map(Path,[__file__,runner.__file__,history.__file__,
                    four.__file__,four.h.__file__,radar.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exe = history.native(build,Path(tmp)/"h4",four.source(),last["native"],True)
        runner.run(first["batches"],data,exe,fw,fn=collect)
    radar.decisions(data["batches"],fw,paper.MIN_STOP_FRACTION,history.WINDOWS)
    data["verified_v3"] = verify(first["batches"],data["batches"])
    for name in history.WINDOWS:
        rows = [r for b in data["batches"] if b["period"]==name for r in b["rows"] if r["arm"] in ARMS]
        print(name,len(rows),Counter(r["arm"] for r in rows if "levels" in r and r["model"]!="M2-D"),flush=True)
    print("verified",data["verified_v3"],"clipped",sum(b.get("clipped",0) for b in data["batches"]))
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Carry the archived desktop 30m preset back two half-years on verified inputs.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_add_half <directory>
Each complete pair of M15 bars is observed at its M30 close. V3 retains its
auxiliary M15 history. The desktop fixed-H1 V4.2 branch receives no such history.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile

from . import capital as c
from . import chart_mac_half as mac
from . import early_history as history
from . import early_mac as early
from . import observe as o
from . import peers as p
from . import radar

BASE = p.ROOT/"exp-spike-chart-mac-half-okx26-20261219-v1"
FEED = "5d41101378972f0c1e7ba0f7bcb0ca76165b76c26a899906b1cd894988c09550"
META = ("start","week","monday","cutoff","period","expires","missing","feed_sha","prefix_check","clip_sha")


def clipped(full,part,cut):
    """Compare all ranked radar observations through a separately truncated input."""
    assert part["rows"]==[r for r in full["rows"] if r["t"]<=cut]
    assert part["history_checks"]==2*part["decisions"]<=full["history_checks"]
    return len(part["rows"])


def collect(exe,fw,symbols,b):
    batch = {k:b[k] for k in META if k in b}
    full = mac.half.scan(exe,fw,symbols,b)
    assert full["history_checks"]==2*full["decisions"]
    if b.get("prefix_check"):
        part = mac.half.scan(exe,fw,symbols,b,True)
        batch["clipped"] = clipped(full,part,b["prefix_check"])
    return dict(batch,**full)


def run(jobs,data,exe,fw,fn=collect):
    def work(b):
        return fn(exe,fw,data["symbols"],b)
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i,b in enumerate(pool.map(work,jobs),1):
            data["batches"].append(b)
            if i%15==0:
                print(i,len(jobs),flush=True)


def main(root):
    out = root/"okx26-mac-add-half.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = p.archive(BASE/"okx26-chart-mac-half.json.gz",FEED)
    archived = p.archive(early.FOLDER/"okx26-early-single.json.gz",early.FEED)
    assert o.sha(mac.TAB)==mac.TAB_SHA==prior["chart_tab"]
    assert prior["generator"]==o.sha(Path(mac.__file__)) and prior["aggregator"]==o.sha(Path(mac.half.__file__))
    assert prior["native"]["engines"]==radar.ENGINES and prior["period"]=="m30"
    build,fw,paper = o.load_adapter()
    assert {k:tuple(v) for k,v in archived["windows"].items()}==history.WINDOWS
    assert archived["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert all(archived[k]==prior[k] for k in ("symbols","first","minimum_stop"))
    jobs = archived["batches"]
    schedule = list(history.schedule(fw,archived["first"]))
    assert len(jobs)==len(schedule)==len({b["feed_sha"] for b in jobs})
    assert all(all(b[k]==v for k,v in s.items()) for b,s in zip(jobs,schedule))
    data = {k:archived[k] for k in ("symbols","first","windows","minimum_stop")}
    data.update(inputs=[early.FEED,FEED],batches=[],native=prior["native"],period="m30",chart_tab=mac.TAB_SHA,
                sources={v.name:o.sha(v) for v in map(Path,[__file__,mac.__file__,mac.half.__file__,
                         history.__file__,radar.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exe = history.native(build,Path(tmp)/"M30",mac.source(),data["native"],False)
        run(jobs,data,exe,fw)
    radar.decisions(data["batches"],fw,paper.MIN_STOP_FRACTION,history.WINDOWS)
    for name in history.WINDOWS:
        batches = [b for b in data["batches"] if b["period"]==name]
        print(name,len(batches),sum("clipped" in b for b in batches),sum(b["history_checks"] for b in batches),
              sum(b["history_diffs"] for b in batches),sum("levels" in r for b in batches for r in b["rows"]),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

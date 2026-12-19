"""Change only single-side to both-side H1 confirmation for upper recovery.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_upper_both <directory>
Keep the same research Swift delta and every time boundary. Validate the
exhaustive clipped prefixes separately and verify the single run's schedule.
"""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_recovery_sides as ref
from . import mac_upper_recovery as single
from . import observe as o
from . import peers as p
from . import radar


def source():
    text = single.source()
    mode = "confirmationMode: .singleSide"
    assert text.count(mode)==2
    return single.apply_once(text.replace(mode,"confirmationMode: .bothSides"),
                             [('observer.capture("V4.2",','observer.capture("V4.2-both",')])


def verify(a,b):
    assert all(a.get(k)==b.get(k) for k in (*single.low.packets.fixed.META,"decisions"))
    assert ("clipped" in a)==("clipped" in b)
    assert all(r["arm"]=="V4.2-both" and r["event"].startswith("V4.2-both/") for r in b["rows"])


def main(root):
    out = root/"okx26-mac-upper-both.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(ref.BASE/"okx26-mac-upper-recovery.json.gz",ref.FEED)
    assert old["sources"][Path(single.__file__).name]==o.sha(Path(single.__file__))
    assert old["native"]["engines"]==radar.ENGINES
    jobs = {b["feed_sha"]:b for b in old["batches"]}
    build,fw,paper = o.load_adapter()
    assert paper.MIN_STOP_FRACTION==old["minimum_stop"]
    data = {k:old[k] for k in ("symbols","first","minimum_stop","chart_tab","windows")}
    data.update(inputs=[ref.FEED,*old["inputs"]],batches=[],sources=dict(old["sources"]))
    data["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,ref.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = folder/"main.swift"
        path.write_text(source())
        exe = radar.compile_native(build,folder,depth=True,bridge=path,transform=single.mirror)
        data["native"] = dict(bridge=o.sha(path),generated=o.sha(folder/"Source.swift"),engines=radar.ENGINES,
                              desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        assert all(data["native"][k]==old["native"][k] for k in ("generated","swift","desk"))
        single.low.packets.fixed.run(list(jobs.values()),data,exe,fw,fn=single.collect)
    index = {b["feed_sha"]:b for b in data["batches"]}
    assert index.keys()==jobs.keys()
    data["batches"] = []
    for b in old["batches"]:
        row = deepcopy(index[b["feed_sha"]])
        row.update({k:b[k] for k in single.low.packets.fixed.META if k in b})
        verify(b,row)
        data["batches"].append(row)
    radar.decisions(data["batches"],fw,paper.MIN_STOP_FRACTION,chain.WINDOWS)
    stats = dict(inputs=len(jobs),clips=sum("clipped" in b for b in index.values()),
                 decisions=sum(b["decisions"] for b in index.values()),active=sum(len(b["rows"]) for b in index.values()))
    assert all(stats[k]==old["validation"][k] for k in ("inputs","clips","decisions"))
    data["validation"] = stats
    print(stats,flush=True)
    for name in chain.WINDOWS:
        print(name,sum("levels" in r for b in data["batches"] if b["period"]==name for r in b["rows"]),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

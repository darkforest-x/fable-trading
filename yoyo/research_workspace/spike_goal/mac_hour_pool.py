"""Recover the hourly radar with the archived pending M15 observer.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_hour_pool <directory>
The benchmark is never a target in this feed. Use full NY weekly prefixes
after Monday and verify both later archives before pricing any earlier row.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import early_history as h
from . import early_week as e
from . import mac_add_half as runner
from . import observe as o
from . import peers as p
from . import quarter
from . import radar
from . import reclaim as x

INPUTS = [e.SOURCE,x.qc.FEED,x.uc.FEED]


def inputs():
    early = p.archive(e.EARLY/"okx26-early-history.json.gz",e.SOURCE)
    first = p.archive(x.l.BASE/"okx26-quarter.json.gz",x.qc.FEED)
    last = p.archive(x.wide.BASE/"okx26-recent.json.gz",x.uc.FEED)
    assert first["sources"]==last["sources"] and first["sources"]["engines"]==radar.ENGINES
    assert all(early[k]==first[k]==last[k] for k in ("symbols","first","minimum_stop"))
    assert early["symbols"][0]=="BTC-USDT-SWAP"
    assert {k:tuple(v) for k,v in early["windows"].items()}==h.WINDOWS
    return early,first,last


def prefix(full,part,cut):
    for key in ("rows","expanded","early"):
        assert part[key]==[r for r in full[key] if r["t"]<=cut]
    return len(part["expanded"])+len(part["early"])


def collect(exe,fw,symbols,b):
    assert not b.get("monday")
    def read(cut):
        return radar.scan(exe,fw,symbols,b,cut,compare=True,traps=True,depth=True,quarters=True)
    raw = read(b["cutoff"])
    assert raw["feed_sha"]==b["feed_sha"] and raw["expires"]==b["expires"]
    batch = {k:b[k] for k in runner.META if k in b}
    if at:=b.get("prefix_check"):
        clip = read(at)
        assert clip["feed_sha"]==(b.get("clip_sha") or b["prefix_sha"])
        batch["clipped"] = prefix(raw,clip,at)
    rows = quarter.merge(raw["expanded"],raw["early"])
    assert all(r["symbol"]!=symbols[0] and b["start"]+p.DAY<r["t"]<=b["cutoff"] for r in rows)
    return dict(batch,rows=rows,clocks=raw["clocks"],history_checks=raw["history_checks"])


def replicate(archived,observed):
    assert all(observed[k]==archived[k] for k in ("clocks","feed_sha","history_checks"))
    assert observed["rows"]==[h.four.trim(r) for r in archived["rows"]]
    return dict(period=observed["period"],week=observed["week"],count=len(observed["rows"]))


def main(root):
    out = root/"okx26-mac-hour-pool.json.gz"
    if out.exists():
        raise FileExistsError(out)
    early,first,last = inputs()
    build,fw,paper = o.load_adapter()
    assert early["minimum_stop"]==paper.MIN_STOP_FRACTION
    data = {k:early[k] for k in ("windows","minimum_stop","first","symbols")}
    native = first["sources"]
    assert native["bridge"]==o.sha(radar.BRIDGE) and native["desk"]==o.DESK
    assert native["version"]==subprocess.check_output(["swiftc","--version"],text=True)
    jobs = [b for b in early["batches"] if not b.get("monday")]
    scheduled = [b for b in h.schedule(fw,early["first"]) if not b["monday"]]
    assert len(jobs)==len(scheduled) and all(all(a[k]==v for k,v in b.items()) for a,b in zip(jobs,scheduled))
    data.update(inputs=INPUTS,batches=[],period="1H",native=native,verified=[],
                sources={v.name:o.sha(v) for v in map(Path,[__file__,runner.__file__,h.__file__,
                    h.four.__file__,quarter.__file__,radar.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exe = radar.compile_native(build,Path(tmp),depth=True,quarters=True)
        assert o.sha(exe.parent/"Source.swift")==native["generated"]
        for name in x.WINDOWS:
            ref = next(b for b in first["batches"]+last["batches"] if b["period"]==name and
                       b["start"]>=x.WINDOWS[name][0] and b["cutoff"]-b["start"]>6*p.DAY)
            data["verified"].append(replicate(ref,collect(exe,fw,data["symbols"],ref)))
        print(data["verified"],flush=True)
        runner.run(jobs,data,exe,fw,fn=collect)
    radar.decisions(data["batches"],fw,paper.MIN_STOP_FRACTION,h.WINDOWS)
    for name in h.WINDOWS:
        group = [b for b in data["batches"] if b["period"]==name]
        print(name,len(group),sum(b.get("clipped",0) for b in group),
              sum("levels" in r and r["model"]!="M2-D" for b in group for r in b["rows"]),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

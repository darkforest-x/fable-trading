"""Apply the exact H2 retest research bridge to two earlier half-years.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_two_pool <directory>
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile

from . import capital as c
from . import early_history as history
from . import early_mac as early
from . import mac_two_retest as ret
from . import observe as o
from . import peers as p
from . import radar

BASE = p.ROOT/"exp-spike-mac-two-retest-okx26-20261219-v1"
SOURCE = "8b1418fc95216dd623455ae4f00bcd1471b3f12ec24d0b15b78cb2c7c489e9b9"


def join(data,b,cut):
    left = b["start"]+(0 if b.get("monday") else p.DAY)
    for r in data["early"]:
        ret.checked(r)
        assert left<r["t"]<=cut and not (b.get("monday") and r["arm"]=="V3")
    rows = sorted(data["rows"]+data["early"],key=lambda r:(r["t"],r["event"]))
    assert all(left<r["t"]<=cut for r in rows)
    assert len(rows)==len({(r["event"],r["t"]) for r in rows})
    return rows


def collect(exe,fw,symbols,b):
    batch = {k:b[k] for k in ("start","week","monday","cutoff","period","expires","missing","feed_sha",
                               "prefix_check","clip_sha") if k in b}
    full = ret.two.scan(exe,fw,symbols,b)
    batch["rows"] = join(full,b,b["cutoff"])
    batch.update({k:full[k] for k in ("two_sha","verified_pairs","decisions","evaluated")})
    batch["early"] = len(full["early"])
    if b.get("prefix_check"):
        at = b["prefix_check"]
        part = ret.two.scan(exe,fw,symbols,b,True)
        assert join(part,b,at)==[r for r in batch["rows"] if r["t"]<=at]
        batch["clipped"] = len(part["rows"])+len(part["early"])
    return batch


def main(root):
    out = root/"okx26-mac-two-pool.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = p.archive(BASE/"okx26-mac-two-retest.json.gz",SOURCE)
    template = p.archive(early.FOLDER/"okx26-early-single.json.gz",early.FEED)
    build,fw,paper = o.load_adapter()
    assert prior["native"]["engines"]==radar.ENGINES and prior["period"]=="2H"
    assert {k:tuple(v) for k,v in template["windows"].items()}==history.WINDOWS
    assert template["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert all(template[k]==prior[k] for k in ("minimum_stop","first","symbols"))
    jobs = template["batches"]
    assert len(jobs)==len({b["feed_sha"] for b in jobs})
    schedule = list(history.schedule(fw,template["first"]))
    assert len(jobs)==len(schedule) and all(all(b[k]==v for k,v in s.items()) for b,s in zip(jobs,schedule))
    data = {k:template[k] for k in ("minimum_stop","windows","first","symbols")}
    data.update(inputs=[early.FEED,SOURCE],batches=[],period=prior["period"],native=prior["native"],
                sources={v.name:o.sha(v) for v in map(Path,[__file__,ret.__file__,ret.two.__file__,
                         radar.__file__,history.__file__,ret.f.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        exe = history.native(build,Path(tmp)/"H2",ret.source(),data["native"],True)
        def work(b):
            return collect(exe,fw,data["symbols"],b)
        with ThreadPoolExecutor(max_workers=3) as pool:
            for i,b in enumerate(pool.map(work,jobs),1):
                data["batches"].append(b)
                if i%20==0:
                    print(i,len(jobs),flush=True)
    radar.decisions(data["batches"],fw,paper.MIN_STOP_FRACTION,history.WINDOWS)
    for name in history.WINDOWS:
        batches = [b for b in data["batches"] if b["period"]==name]
        print(name,len(batches),sum("clipped" in b for b in batches),sum(b["verified_pairs"] for b in batches),
              sum(b["early"] for b in batches),sum("levels" in r for b in batches for r in b["rows"]),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

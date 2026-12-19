"""Restore the native M5 structural chart on the earlier registered NY calendar.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_five_pool <directory>
Use the prior closed H1 mother and exact M5 bars. Probe the complete unpinned
box list on shortened prefixes without changing the archived production rule.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import chart_mac_half as mac
from . import early_history as h
from . import early_week as e
from . import local_five as local
from . import mac_add_half as runner
from . import observe as o
from . import peers as p
from . import radar
from . import structure_five as five

LATE = local.BASE
FEED = local.a.FEED
INPUTS = [e.SOURCE,FEED]


def full_list():
    src = five.source()
    token = "Array(boxes.suffix(1))"
    assert src.count(token)==1
    return src.replace(token,"boxes")


def check_clip(full,clip):
    assert clip["rows"]==[r for r in full["rows"] if r["t"]<=clip["until"]]
    assert clip["evaluated"]==2*clip["decisions"]<=2*full["decisions"]
    return dict(clipped=len(clip["rows"]),checks=clip["evaluated"],clip_five_sha=clip["five_sha"])


def collect(exes,fw,symbols,b):
    row = five.scan(exes[0],fw,symbols,b,windows=h.WINDOWS)
    if b.get("prefix_check"):
        clip = five.scan(exes[1],fw,symbols,b,True,windows=h.WINDOWS)
        row.update(check_clip(row,clip))
    return dict({k:b[k] for k in runner.META if k in b},**row)


def repeat(exe,fw,archive):
    rows = []
    for mon in (True,False):
        b = next(v for v in archive["batches"] if bool(v.get("monday"))==mon and v["rows"])
        current = five.scan(exe,fw,archive["symbols"],b)
        assert all(current[k]==b[k] for k in ("five_sha","until","decisions","evaluated"))
        assert current["rows"]==[h.four.trim(r) for r in b["rows"]]
        rows.append(dict(week=b["week"],monday=mon,n=len(current["rows"]),digest=b["five_sha"]))
    return rows


def main(root):
    out = root/"okx26-mac-five-pool.json.gz"
    if out.exists():
        raise FileExistsError(out)
    early = p.archive(e.EARLY/"okx26-early-history.json.gz",e.SOURCE)
    last = p.archive(LATE/"okx26-structure-five.json.gz",FEED)
    assert all(early[k]==last[k] for k in ("symbols","minimum_stop","first"))
    assert mac.TAB_SHA==o.sha(mac.TAB)
    native = last["native"]
    assert native["engines"]==radar.ENGINES and native["desk"]==o.DESK
    assert native["swift"]==subprocess.check_output(["swiftc","--version"],text=True)
    build,fw,paper = o.load_adapter()
    assert early["minimum_stop"]==paper.MIN_STOP_FRACTION
    schedule = list(h.schedule(fw,early["first"]))
    jobs = early["batches"]
    assert len(jobs)==len(schedule)==len({b["feed_sha"] for b in jobs})
    assert all(all(b[k]==v for k,v in s.items()) for b,s in zip(jobs,schedule))
    assert {k:tuple(v) for k,v in early["windows"].items()}==h.WINDOWS
    data = {k:early[k] for k in ("symbols","first","minimum_stop","windows")}
    data.update(batches=[],native=native,inputs=INPUTS,chart=mac.TAB_SHA,period="m5",
                sources={v.name:o.sha(v) for v in map(Path,[__file__,e.__file__,h.__file__,five.__file__,
                           five.BRIDGE,radar.BRIDGE,radar.__file__,five.m.__file__,h.four.__file__,runner.__file__])})
    fingerprint = hashlib.sha256(c.pack([native,INPUTS,data["sources"]])).hexdigest()
    caches = []
    with tempfile.TemporaryDirectory() as tmp:
        exe = h.native(build,Path(tmp)/"fixed",five.source(),native,False)
        folder = Path(tmp)/"full"
        folder.mkdir()
        path = folder/"main.swift"
        path.write_text(full_list())
        probe = radar.compile_native(build,folder,depth=True,bridge=path)
        assert o.sha(folder/"Source.swift")==native["generated"]
        data["probe"] = o.sha(path)
        data["verified"] = repeat(exe,fw,last)
        print(data["verified"],flush=True)
        def job(b):
            cache = root/(".m5-"+fingerprint+"-"+b["feed_sha"]+".json.gz")
            if not cache.exists():
                value = collect((exe,probe),fw,data["symbols"],b)
                with cache.open("xb") as dest:
                    dest.write(c.pack(value))
            return cache
        with ThreadPoolExecutor(max_workers=3) as pool:
            for b,cache in zip(jobs,pool.map(job,jobs)):
                with gzip.open(cache) as stream:
                    v = json.load(stream)
                assert all(v[k]==b[k] for k in runner.META if k in b)
                data["batches"].append(v)
                caches.append(cache)
                if len(caches)%10==0:
                    print(len(caches),len(jobs),flush=True)
    radar.decisions(data["batches"],fw,paper.MIN_STOP_FRACTION,h.WINDOWS)
    for name in h.WINDOWS:
        group = [b for b in data["batches"] if b["period"]==name]
        print(name,{k:sum(b.get(k,0) for b in group) for k in ("decisions","clipped","checks")},
              Counter(t["arm"] for b in group for t in local.a.available(b["rows"])),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(data))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))

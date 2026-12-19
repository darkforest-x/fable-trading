"""Complete the frozen Mac clocks on the prior calendar, without order simulation.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_backward_context <directory>
Run archived generators on the exact weekly inputs. The raw H1 sweep probe
reads the box before the M15 wick. Cross-symbol M3 uses only completed M15.
"""
import gzip
import hashlib
import json
from pathlib import Path
import sys
import tempfile

from . import capital as c
from . import cloud_m4 as peer
from . import early_history as h
from . import early_single as single
from . import mac_add_half as half
from . import mac_backward_native as native
from . import mac_cross_reclaim as reclaim
from . import mac_first_cross as cross
from . import mac_five_pool as five
from . import mac_hour_pool as hour
from . import mac_two_pool as two
from . import observe as o
from . import peer_cloud as cloud
from . import peers as p
from . import radar

SOURCE = p.ROOT/"exp-spike-mac-backward-native-okx26-20261219-v1"/"okx26-mac-backward-native.json.gz"
SHA = "1ac229064a2b2ab7032769c1c9b9f30a5a906867b3c9795c18801ee25e27465c"
WINDOWS = native.base.WINDOWS


def fixed(exe,fw,symbols,b):
    full = single.scan(exe,fw,symbols,b)
    if cut:=b.get("prefix_check"):
        clip = single.scan(exe,fw,symbols,b,True)
        assert clip["rows"]==[r for r in full["rows"] if r["t"]<=cut]
        full["clipped"] = len(clip["rows"])
    v3 = [r for r in full["rows"] if r["arm"]=="V3"]
    full["verified"] = cloud.wf.verify(v3,b.get("m15",[]),b["cutoff"])
    return dict({k:b[k] for k in half.META if k in b},**full)


def peers(exe,fw,symbols,b):
    full = cloud.scan(exe,fw,symbols,b,b["m15"])
    if cut:=b.get("prefix_check"):
        clip = cloud.scan(exe,fw,symbols,b,b["m15"],True)
        for s,v in clip["states"].items():
            assert full["states"][s][:len(v)]==v
        full.update(clipped=clip["clocks"],prefix=cut)
    return dict({k:b[k] for k in half.META if k in b},**full)


def structure(exes,fw,symbols,b):
    full = five.five.scan(exes[0],fw,symbols,b,windows=WINDOWS)
    if b.get("prefix_check"):
        part = five.five.scan(exes[1],fw,symbols,b,True,windows=WINDOWS)
        full.update(five.check_clip(full,part))
    return dict({k:b[k] for k in half.META if k in b},**full)


def calendar(original):
    full = original["batches"]
    weekly = {b["feed_sha"]:b for b in original["weekly"]["batches"]}
    assert len(weekly)==len(original["weekly"]["batches"])
    assert set(weekly)=={b["feed_sha"] for b in full if not b["monday"]}
    jobs = []
    for b in full:
        task = {k:b[k] for k in half.META if k in b}
        if not b["monday"]:
            ref = weekly[b["feed_sha"]]
            assert all(ref[k]==v for k,v in task.items())
            task["m15"] = ref["m15"]
        jobs.append(task)
    return jobs


def sources():
    yield "fixed",cross.mac.FOLDER/"okx26-early-single.json.gz",cross.mac.FEED,single.chart.source,fixed
    yield "cross",reclaim.ROOT/"okx26-mac-first-cross.json.gz",reclaim.FEED,cross.source,cross.collect
    yield "peers",peer.BASE/"okx26-peer-cloud.json.gz",peer.VOTES,cloud.source,peers
    yield "half",half.BASE/"okx26-chart-mac-half.json.gz",half.FEED,half.mac.source,half.collect
    yield "two",two.BASE/"okx26-mac-two-retest.json.gz",two.SOURCE,two.ret.source,two.collect
    yield "hour",hour.x.l.BASE/"okx26-quarter.json.gz",hour.x.qc.FEED,radar.BRIDGE.read_text,hour.collect
    yield "five",five.LATE/"okx26-structure-five.json.gz",five.FEED,five.five.source,structure


def capture(build,fw,ledger,jobs,kind,archive,source,fn):
    for k in ("symbols","minimum_stop","first"):
        assert k not in archive or archive[k]==ledger[k]
    meta = archive["sources" if kind=="hour" else "native"]
    assert meta["engines"]==radar.ENGINES and meta["desk"]==o.DESK
    selected = [b for b in jobs if not b["monday"] or kind not in ("hour","peers")]
    out = dict(native=meta,batches=[],symbols=ledger["symbols"])
    with tempfile.TemporaryDirectory() as tmp:
        exe = h.native(build,Path(tmp)/kind,source(),meta,kind in ("two","hour"))
        if kind=="five":
            folder = Path(tmp)/"probe"
            folder.mkdir()
            path = folder/"main.swift"
            path.write_text(five.full_list())
            probe = radar.compile_native(build,folder,depth=True,bridge=path)
            assert o.sha(folder/"Source.swift")==meta["generated"]
            out["probe"] = o.sha(path)
            out["verified"] = five.repeat(exe,fw,archive)
            exe = (exe,probe)
        if kind=="hour":
            old = next(b for b in archive["batches"] if not b.get("monday") and len(b["rows"]))
            out["verified"] = hour.replicate(old,fn(exe,fw,out["symbols"],old))
        if kind=="fixed":
            out["verified"] = [single.compare(single.scan(exe,fw,out["symbols"],b)["rows"],
                                                 b["rows"],b["cutoff"]) for b in archive["batches"][:3]]
        half.run(selected,out,exe,fw,fn=fn)
    assert [b["feed_sha"] for b in out["batches"]]==[b["feed_sha"] for b in selected]
    if kind not in ("cross","peers"):
        radar.decisions(out["batches"],fw,ledger["minimum_stop"],WINDOWS)
    return out


def main(root):
    out = root/"okx26-mac-backward-context.json.gz"
    if out.exists():
        raise FileExistsError(out)
    ledger = p.archive(SOURCE,SHA)
    build,fw,paper = o.load_adapter()
    assert ledger["minimum_stop"]==paper.MIN_STOP_FRACTION and ledger["desk"]==o.DESK
    assert o.sha(half.mac.TAB)==half.mac.TAB_SHA
    jobs = calendar(ledger)
    assert {k:tuple(v) for k,v in ledger["windows"].items()}==WINDOWS
    files = [__file__,native.__file__,h.__file__,single.__file__,single.chart.__file__,cloud.__file__,
             cloud.BRIDGE,half.__file__,half.mac.__file__,half.mac.half.__file__,two.__file__,two.ret.__file__,
             two.ret.two.__file__,hour.__file__,hour.quarter.__file__,cross.__file__,five.__file__,five.five.__file__,
             five.five.BRIDGE,radar.BRIDGE,radar.__file__,cloud.wf.__file__,half.mac.TAB,o.__file__,p.__file__,c.__file__]
    data = {k:ledger[k] for k in ("symbols","first","windows","minimum_stop","versions","costs","risk","desk","swift")}
    data.update(inputs=[SHA],sources={f.name:o.sha(f) for f in map(Path,files)})
    cached = []
    for kind,path,digest,source,fn in sources():
        data["inputs"].append(digest)
        code = hashlib.sha256(c.pack([SHA,digest,data["sources"],kind])).hexdigest()
        cache = root/(".partial-"+code+".json.gz")
        if not cache.exists():
            print("replaying",kind,flush=True)
            record = capture(build,fw,ledger,jobs,kind,p.archive(path,digest),source,fn)
            packed = c.pack(record)
            with cache.open("xb") as stream:
                stream.write(packed)
        with gzip.open(cache) as stream:
            data[kind] = json.load(stream)
        rows = data[kind]["batches"]
        print(kind,len(rows),sum(len(b.get("rows",())) for b in rows),
              sum("levels" in r for b in rows for r in b.get("rows",())),flush=True)
        cached.append(cache)
    assert sum(b["verified"] for b in data["peers"]["batches"])==sum(b["verified"] for b in data["fixed"]["batches"])
    with out.open("xb") as stream:
        stream.write(c.pack(data))
    for cache in cached:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))

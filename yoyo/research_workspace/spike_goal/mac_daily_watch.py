"""Admit lower-clock V3 longs during a visible daily Mac M1-C recovery watch.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_daily_watch <directory>
The desk environment observes unmodified native daily radar decisions. The
account reuses frozen Nautilus receipts and their original control cohorts.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_daily_structure as daily
from . import mac_daily_structure_capital as native
from . import mac_native_traps_capital as prior
from . import observe as o
from . import peers as p
from . import radar

SOURCE = p.ROOT/"exp-spike-mac-daily-structure-okx26-20261219-v1"/"okx26-mac-daily-structure.json.gz"
PREFIX = "D1Watch/"
MODULE = "yoyo.research_workspace.spike_goal.mac_daily_watch"


def source():
    """Append telemetry to the selected head only. Do not re-rank or inspect historical labels."""
    body = daily.BRIDGE.read_text()
    marker = "        guard let head = snap.liveRadar, RadarProbe.latest != nil else { continue }"
    assert body.count(marker)==1
    probe = """        if let head = snap.liveRadar, head.kind == .m1c, head.stage == .watching,
           let a = RadarProbe.latest, a.isRecovery, let box = boxes.last, let broken = box.invalidatedAt {
            precondition(head.rangeKey == a.rangeKey && a.kind == head.kind && a.stage == head.stage)
            precondition(a.isLiveRange && a.isLong && head.tradePlan == nil && broken <= cut)
            trace.append(["watch":arm, "t":Int(cut)*1000, "key":a.rangeKey, "origin":Int(a.originTime)*1000,
                          "extreme":a.originPrice, "ready":Int(box.readyTime)*1000, "broken":Int(broken)*1000,
                          "high":box.high, "low":box.low, "lower":box.lower, "mid":box.midpoint])
        }
"""
    return radar.BRIDGE.read_text().split("let msg = try JSONDecoder()")[0]+body.replace(marker,probe+marker)


def capture(out):
    old = p.archive(SOURCE,native.DIGEST)
    build,fw,paper = o.load_adapter()
    assert old["sources"][daily.BRIDGE.name]==o.sha(daily.BRIDGE)
    assert old["sources"]["mac_daily_structure.py"]==o.sha(Path(daily.__file__))
    assert old["minimum_stop"]==paper.MIN_STOP_FRACTION and old["native"]["engines"]==radar.ENGINES
    with fw.connect(o.RUNTIME,"BTC-USDT-SWAP") as db:
        btc = daily.old.candles(fw._read(db,"BTC-USDT-SWAP","1H",daily.old.H,
                                        daily.capacity.warm_starts(daily.START)["1H"],daily.END))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        bridge = folder/"main.swift"
        bridge.write_text(source())
        exe = radar.compile_native(build,folder,depth=True,bridge=bridge)
        assert old["native"]["generated"]==o.sha(folder/"Source.swift")
        with ThreadPoolExecutor(max_workers=3) as workers:
            scans = list(workers.map(lambda s:daily.scan(exe,fw,s,old["first"],btc),old["symbols"]))
        data = dict(bridge=o.sha(bridge),code=o.sha(Path(__file__)),input=native.DIGEST,windows=chain.WINDOWS,
                    swift=subprocess.check_output(["swiftc","--version"],text=True),watch={})
    for new,ref in zip(scans,old["packets"]):
        data["watch"][new["symbol"]] = [v for v in new["trace"] if "watch" in v]
        new["trace"] = [v for v in new["trace"] if "watch" not in v]
        assert json.loads(json.dumps(new,allow_nan=False))==ref
    assert len(data["watch"])==len(old["symbols"])==len(scans)
    with out.open("xb") as f:
        f.write(c.pack(data))


def calendar(watches):
    """A missing next daily observation expires the prior state, including after a gap."""
    lookup = {}
    for symbol,rows in watches.items():
        for v in rows:
            t = v["t"]
            assert t%p.DAY==v["origin"]%p.DAY==0
            assert v["ready"]<v["broken"]<=v["origin"]+p.DAY<=t
            assert 0<v["lower"]<v["low"]<v["mid"]<v["high"]
            key = (symbol,t)
            arm = v["watch"]
            assert arm in ("V4.2","V4.2-both") and arm not in lookup.setdefault(key,{})
            lookup[key][arm] = v
    return lookup


def qualify(items,lookup,grid):
    """At signal close require an already visible same-coin recovery, never the later entry quote."""
    proof = {}
    for t in items:
        if t["draw"] or t["side"]!=1 or "V3" not in t["event"].split("/"):
            continue
        k,s,signal = t["event"],t["symbol"],t["time"]-o.FIVE
        assert grid[t["i"]-1]==signal and k not in proof
        day = signal//p.DAY*p.DAY
        state = lookup.get((s,day),{})
        before = lookup.get((s,day-p.DAY),{})
        modes = [arm for arm,v in state.items() if day<signal or
                 (arm in before and all(before[arm][x]==v[x] for x in ("key","origin","ready")))]
        if modes:
            proof[k] = dict(symbol=s,signal=signal,day=day,modes=sorted(modes),model=t["model"])
    return proof


def evaluate(name,inputs,lookup):
    _,_,broad,market,grid = inputs
    proof = qualify(broad["tickets"],lookup,grid)
    mid = prior.seat.mid
    data = mid.extension(name,inputs,broad,set(proof),PREFIX)
    only = mid.half.add.obs.pc.subset(broad,set(proof))
    data.update(proof=proof,standalone=prior.measure(only,market,grid))
    a = data["accounts"]["all"]
    print(name,len(proof),len(data["copies"]),a["impact"]["added"],round(a["end"],2),flush=True)
    return data


def main(root):
    out = root/"okx26-mac-daily-watch.json.gz"
    if out.exists():
        raise FileExistsError(out)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"capture.gz"
        subprocess.run([str(o.ROOT/".venv/bin/python"),"-m",MODULE,"--capture",str(path)],check=True)
        feed = p.archive(path,o.sha(path))
    assert feed["input"]==native.DIGEST and feed["code"]==o.sha(Path(__file__))
    assert {k:tuple(v) for k,v in feed["windows"].items()}==chain.WINDOWS
    result,start = prior.baseline()
    result["inputs"].append(native.DIGEST)
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,native.__file__,daily.__file__,
        daily.BRIDGE,radar.BRIDGE,radar.__file__,prior.seat.mid.__file__])})
    result["daily"] = feed
    lookup = calendar(feed["watch"])
    for name in chain.WINDOWS:
        result["periods"][name] = evaluate(name,start(name),lookup)
    with out.open("xb") as f:
        f.write(c.pack(result))


if __name__=="__main__":
    if sys.argv[1]=="--capture":
        capture(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

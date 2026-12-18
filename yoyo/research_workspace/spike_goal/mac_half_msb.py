"""Observe the native M30 M1-C lower sweep before any V4 trade is required.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_half_msb <directory>
A watch is available only on the first closed radar snapshot where it appears.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import four_retest as four
from . import mac_half_local as local
from . import observe as o
from . import radar

mac, fixed = local.mac, local.fixed
WATCH = """
            if mode == .singleSide {
                for (k, pair) in RadarProbe.ranked(snapshot.liveRadar).enumerated() {
                    let (a, r) = pair
                    guard r.kind == .m1c, r.stage == .msbConfirmed || r.stage == .active,
                          r.factorTags.contains("-1.618") else { continue }
                    let id = ["V4.2",sym,r.rangeKey,r.kind.rawValue,String(Int(a.originTime))].joined(separator: "/")
                    guard watchSeen.insert(id).inserted else { continue }
                    precondition(a.isLiveRange && a.isLong && a.kind == r.kind && a.stage == r.stage)
                    precondition(a.rangeKey == r.rangeKey && a.originTime < at)
                    let msb = a.msbConfirmedTime!
                    let box = ranges.last(where: { $0.id == r.rangeKey })!
                    precondition(msb <= at && box.readyTime <= at)
                    watches.append(["event":id, "symbol":sym, "stage":r.stage.rawValue,
                        "t":Int(at)*1000, "msb":Int(msb)*1000, "origin":Int(a.originTime)*1000,
                        "ready":Int(box.readyTime)*1000, "rank":k+1, "score":r.qualityScore!.score,
                        "upper":box.high, "lower_extension":box.lower, "active":r.stage == .active])
                }
            }
"""


def source():
    body = mac.source()
    hook = '            collect(mode == .singleSide'
    for a,b in (("var observer = Observer()","var watchSeen = Set<String>()\nvar watches = [[String:Any]]()\nvar observer = Observer()"),
                (hook,WATCH+hook),('"rows":observer.rows','"watches":watches,"rows":observer.rows')):
        assert body.count(a)==1
        body = body.replace(a,b)
    return body


def verify(full,old):
    assert full["half_sha"]==old["half_sha"]
    assert [four.trim(r) for r in old["rows"]]==full["rows"]
    assert full["history_checks"]==2*full["decisions"]==old["history_checks"]
    assert full["history_diffs"]==old["history_diffs"]
    watches = {w["event"]:w for w in full["watches"]}
    assert len(watches)==len(full["watches"])
    for w in watches.values():
        assert w["origin"]<w["msb"]<=w["t"]<=old["cutoff"] and w["ready"]<=w["t"]
        assert w["t"]%mac.half.STEP==0 and w["rank"]>=1
    for r in full["rows"]:
        if r["arm"]=="V4.2" and r["model"]=="M1-C" and r["swept"]:
            w = watches[r["event"]]
            assert w["t"]<=r["t"] and w["origin"]==r["origin"] and w["symbol"]==r["symbol"]


def collect(exe,fw,symbols,b):
    full = mac.half.scan(exe,fw,symbols,b)
    verify(full,b)
    result = dict(feed_sha=b["feed_sha"],half_sha=full["half_sha"],watches=full["watches"],
                  checks=full["history_checks"],active_rows=len(full["rows"]))
    if cut:=b.get("prefix_check"):
        part = mac.half.scan(exe,fw,symbols,b,True)
        result["clipped"] = fixed.clipped(full,part,cut)
        assert part["watches"]==[w for w in full["watches"] if w["t"]<=cut]
        result["clipped_watches"] = len(part["watches"])
    return result


def main(root):
    out = root/"okx26-mac-half-msb.json.gz"
    if out.exists():
        raise FileExistsError(out)
    first,last = local.inputs()
    build,fw,paper = o.load_adapter()
    assert first["minimum_stop"]==paper.MIN_STOP_FRACTION
    unique = {b["feed_sha"]:b for b in first["batches"]+last["batches"]}
    data = dict(inputs=[local.FEED,fixed.FEED],symbols=first["symbols"],batches=[],
                windows=local.chain.WINDOWS,sources={v.name:o.sha(v) for v in map(Path,
                [__file__,local.__file__,fixed.__file__,four.__file__,mac.__file__,mac.half.__file__,radar.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = folder/"main.swift"
        path.write_text(source())
        exe = radar.compile_native(build,folder,depth=True,bridge=path)
        data["native"] = dict(bridge=o.sha(path),generated=o.sha(folder/"Source.swift"),engines=radar.ENGINES,
                              desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        assert data["native"]["generated"]==first["native"]["generated"]
        fixed.run(list(unique.values()),data,exe,fw,fn=collect)
    assert list(unique)==[b["feed_sha"] for b in data["batches"]]
    print({k:sum(b.get(k,0) for b in data["batches"]) for k in ("checks","active_rows","clipped_watches")})
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

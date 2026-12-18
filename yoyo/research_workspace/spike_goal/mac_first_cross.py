"""Read raw lower 1.618 crossings from the native Mac single H1 box on M15.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_first_cross <directory>
Use the box displayed at bar open, before the wick and any new hourly pivot.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import early_mac as mac
from . import mac_half_local as packets
from . import observe as o
from . import peers as p
from . import radar

BRIDGE = """
let start = msg.start + (CommandLine.arguments.contains("--monday") ? 0.0 : 86400.0)
let exhaustive = CommandLine.arguments.contains("--exhaustive")
let compare = true, traps = true
precondition(StructureRangeSettings.default.rangePeriod(for: .m15) == .h1)
var rows = [[String:Any]]()
var decisions = 0
var known = 0
for sym in msg.book.keys.sorted() {
    let a = msg.book[sym]!
    var hour = -1.0
    var box: StructureRange?
    var seen = Set<String>()
    for at in stride(from: start + 900, through: msg.cut, by: 900.0) {
        decisions += 1
        let opening = at - 900
        let via = floor(opening / 3600) * 3600
        if hour != via || exhaustive {
            box = StructureRangeEngine.compute(candles: closed(a.h,3600,via),period: .h1,cutoffTime: via,
                      useLastTest:true,confirmationMode: .singleSide).last
            hour = via
        }
        guard let b = box else { continue }
        known += 1
        let q = closed(a.q,900,at)
        let previous = q[q.count-2]
        let bar = q.last!
        precondition(previous.time + 900 == opening && bar.time == opening && b.readyTime <= opening)
        guard previous.close >= b.lower && bar.low < b.lower && seen.insert(b.id).inserted else { continue }
        rows.append(["event":"V4.2/" + sym + "/" + b.id + "/cross/" + msg.week, "symbol":sym,
                     "ready":Int(b.readyTime)*1000, "t":Int(at)*1000, "previous":previous.close,
                     "low":bar.low, "line":b.lower, "bottom":b.low, "upper":b.high,
                     "invalidated":!b.isActive(at:opening)])
    }
}
let report: [String:Any] = ["rows":rows,"decisions":decisions,"known":known]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:report))
"""


def source():
    native = mac.s.chart.source()
    marker = "let reference = msg.book"
    assert native.count(marker)==1
    return native[:native.index(marker)]+BRIDGE


def inputs():
    prior = p.archive(mac.FOLDER/"okx26-early-single.json.gz",mac.FEED)
    latest = p.archive(*mac.s.ll.FIXED["15m"])
    for original,payload in zip((prior,latest),packets.inputs()):
        assert original["symbols"]==payload["symbols"] and original["native"]["generated"]==payload["native"]["generated"]
        assert {(b["period"],b["feed_sha"]) for b in original["batches"]}=={
            (b["period"],b["feed_sha"]) for b in payload["batches"]}
        yield original,payload


def check(row,start,cut):
    assert start<row["t"]<=cut and row["t"]%o.QUARTER==0
    assert row["ready"]<=row["t"]-o.QUARTER
    assert row["previous"]>=row["line"]>row["low"]>0
    assert row["upper"]>row["bottom"] and row["line"]==row["bottom"]-.618*(row["upper"]-row["bottom"])


def scan(exe,fw,symbols,b,short=False):
    cut = b["prefix_check" if short else "cutoff"]
    raw,expiry,n = radar.payload(fw,symbols,b,cut)
    cmd = [exe]
    if b.get("monday"):
        raw = mac.s.mon.strip_prices(raw)
        cmd.append("--monday")
    if short:
        cmd.append("--exhaustive")
    assert expiry==b["expires"] and hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    result = json.loads(subprocess.check_output(cmd,input=raw))
    start = b["start"]+(0 if b.get("monday") else p.DAY)
    assert result["decisions"]==n*((cut-start)//o.QUARTER)
    assert len(result["rows"])==len({r["event"] for r in result["rows"]})
    for r in result["rows"]:
        check(r,start,cut)
    return result


def collect(exe,fw,symbols,b):
    full = scan(exe,fw,symbols,b)
    if cut:=b.get("prefix_check"):
        part = scan(exe,fw,symbols,b,True)
        assert part["rows"]==[r for r in full["rows"] if r["t"]<=cut]
        full["clipped"] = len(part["rows"])
    return dict(full,feed_sha=b["feed_sha"])


def main(root):
    out = root/"okx26-mac-first-cross.json.gz"
    if out.exists():
        raise FileExistsError(out)
    pairs = list(inputs())
    unique = {b["feed_sha"]:b for _,doc in pairs for b in doc["batches"]}
    build,fw,_ = o.load_adapter()
    data = dict(inputs=[mac.FEED,mac.s.ll.FIXED["15m"][1],packets.FEED,packets.fixed.FEED],
                symbols=pairs[0][0]["symbols"],windows=chain.WINDOWS,batches=[],
                sources={q.name:o.sha(q) for q in map(Path,[__file__,mac.s.chart.__file__,packets.__file__,
                                              packets.fixed.__file__,radar.__file__])})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = folder/"main.swift"
        path.write_text(source())
        exe = radar.compile_native(build,folder,depth=True,bridge=path)
        data["native"] = dict(bridge=o.sha(path),generated=o.sha(folder/"Source.swift"),engines=radar.ENGINES,
                              desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        assert data["native"]["generated"]==pairs[0][0]["native"]["generated"]
        packets.fixed.run(list(unique.values()),data,exe,fw,fn=collect)
    assert list(unique)==[b["feed_sha"] for b in data["batches"]]
    print({k:sum(b.get(k,0) for b in data["batches"]) for k in ("clipped","decisions","known")})
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

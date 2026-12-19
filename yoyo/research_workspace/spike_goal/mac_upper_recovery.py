"""Research-only upper H1 recovery on the Mac M15 chart.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_upper_recovery <directory>
Apply a checked delta to an ephemeral Swift build only. All native short prices,
filters, timing constants and quality scores remain in the original M1-D code.
"""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_first_cross as low
from . import mac_half_follow as m
from . import observe as o
from . import radar
from . import reclaim


def apply_once(text, pairs):
    for old,new in pairs:
        if text.count(old)!=1:
            raise ValueError("Unexpected native anchor: "+old)
        text = text.replace(old,new)
    return text


def mirror(text):
    """Mirror only the separate expired-box branch. No price inversion or shifted clock."""
    start = text.index("    private static func recovery(")
    end = text.index("    static func compute(",start)
    leg = apply_once(text[start:end],[
        ("original.lower1618 > 0","original.upper1618 > 0"),
        ("bars[last - count].close < original.low, bars[last].close < original.low",
         "bars[last - count].close > original.high, bars[last].close > original.high"),
        ("bar.low < original.lower1618","bar.high > original.upper1618"),
        ("bar.close >= original.low","bar.close <= original.high"),
        ("bar.close >= original.mid","bar.close <= original.mid"),
    ])
    assert leg.count("bar.close < original.lower1618")==2
    leg = leg.replace("bar.close < original.lower1618","bar.close > original.upper1618")
    assert "original.lower1618" not in leg
    tail = apply_once(text[end:],[("if settings.showM1C {","if settings.showM1D {")])
    head = apply_once(text[:start],[
        ("enabled.enabledModelList where kind != .m1c","enabled.enabledModelList where kind != .m1d"),
        ("range.recoverySweepTime == nil || radar?.kind == .m1c",
         "range.recoverySweepTime == nil || radar?.kind == .m1d"),
        ("var shortSt = M1SideState()","var shortSt = M1SideState(armed: range.recoverySweepTime != nil)"),
        ("shortSt.anchorBound = hit1618 ?","shortSt.anchorBound = hit1618 && range.recoverySweepTime == nil ?"),
        ("if b.close < bound && b.close < shortSt.msbPrice {",
         """if b.close < bound && b.close < shortSt.msbPrice {
                            if range.recoverySweepTime != nil {
                                shortSt.skippedPastMid = b.close <= range.mid
                                shortSt.confirmedIdx = i
                                shortConfirmed.append(shortSt)
                                break
                            }"""),
        ("// ---- M1-C (Long: Strict Sweep","if range.recoverySweepTime != nil { continue }\n"
         "            // ---- M1-C (Long: Strict Sweep"),
        ("range.recoverySweepTime != nil && bars[confirmIdx].close >= range.mid",
         "range.recoverySweepTime != nil && bars[confirmIdx].close <= range.mid"),
        ("let reclaimLine = recovery ? range.low","let reclaimLine = recovery ? range.high"),
        ("if b.high >= zoneLow {", 'if recovery && b.close <= range.mid { return (nil, "PastMid", touchedEdge, touchedDeep) }\n'
         "                        if b.high >= zoneLow {"),
        ("if !touchedEdge && impulse > 0 && postImpulseExt < msbPrice",
         "if !recovery && !touchedEdge && impulse > 0 && postImpulseExt < msbPrice"),
        ("postImpulseExt = min(postImpulseExt, b.low)",
         "if recovery && bestTrig != nil { break }\n                        postImpulseExt = min(postImpulseExt, b.low)"),
        ("let (sdLo, sdHi) = sdZoneBounds(isLong: false, anchorBound: bound, msbPrice: msbP, sweepExtreme: swpHi",
         "let (sdLo, sdHi) = range.recoverySweepTime != nil ? (range.high, swpHi) : "
         "sdZoneBounds(isLong: false, anchorBound: bound, msbPrice: msbP, sweepExtreme: swpHi"),
        ("midEndTime: isLiveRange ? projEndTime : range.expiresTime,\n                        midPrice: range.mid\n",
         "midEndTime: isLiveRange ? projEndTime : range.expiresTime,\n"
         "                        midPrice: range.mid, isRecovery: range.recoverySweepTime != nil\n"),
    ])
    return head+leg+tail


def source():
    # Monday packets omit both unavailable weekly prices. A structure never needs them.
    head = low.source().split("let msg = try JSONDecoder()",1)[0]
    body = reclaim.BRIDGE.read_text()
    left,right = body.index("            if sym =="),body.index("            let prior =")
    return head+apply_once(body[:left]+body[right:],[
        (' where sym != "BTC-USDT-SWAP"',''),
        ('msg.start + 86400 + 900','msg.start + (CommandLine.arguments.contains("--monday") ? 0 : 86400) + 900'),
        ('if hour != via {','if hour != via || exhaustive {'),
        ('a.kind == .m1c','a.kind == .m1d'),
        ('precondition(a.isLong','precondition(!a.isLong'),
        ('observer.capture("reclaim"','observer.capture("V4.2"'),
        ('= box.lower','= box.upper'),
    ])


def check(r,start,cut):
    """The first visible plan can predate the packet opening. Never backdate the order."""
    assert start<r["t"]<=cut and r["t"]%o.QUARTER==0
    assert r["recovery"] and r["side"]==-1 and r["model"]=="M1-D"
    assert r["ready"]<r["broken"]<=r["origin"]+o.QUARTER<r["msb"]<=r["plan_time"]<r["t"]
    assert r["line"]==r["high"]+.618*(r["high"]-r["low"])
    assert r["target"]==r["low"] and r["mid"]==(r["low"]+r["high"])*.5
    assert r["high"]>r["reference"]>r["mid"] and r["stop"]==r["extreme"]*1.0015
    assert r["extreme"]>r["high"] and r["swept"]==(r["extreme"]>r["line"])
    if r["plan_time"]+o.QUARTER==r["t"]:
        assert r["reference"]==r["close"]


def collect(exe,fw,symbols,b):
    scan = m.scoped(low.scan,check=check)
    return m.scoped(low.collect,scan=scan)(exe,fw,symbols,b)


def main(root):
    out = root/"okx26-mac-upper-recovery.json.gz"
    if out.exists():
        raise FileExistsError(out)
    pairs = list(low.inputs())
    batches = [b for _,doc in pairs for b in doc["batches"]]
    first = pairs[0][1]
    unique = {b["feed_sha"]:b for b in batches}
    build,fw,paper = o.load_adapter()
    assert first["minimum_stop"]==paper.MIN_STOP_FRACTION
    data = {k:first[k] for k in ("symbols","first","minimum_stop","chart_tab")}
    data.update(inputs=[low.mac.FEED,low.mac.s.ll.FIXED["15m"][1],low.packets.FEED,low.packets.fixed.FEED],
                windows=chain.WINDOWS,batches=[],sources={v.name:o.sha(v) for v in map(Path,
                [__file__,low.__file__,low.mac.s.chart.__file__,m.__file__,low.packets.__file__,low.packets.fixed.__file__,
                 radar.__file__,radar.BRIDGE,reclaim.BRIDGE])})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        path = folder/"main.swift"
        path.write_text(source())
        exe = radar.compile_native(build,folder,depth=True,bridge=path,transform=mirror)
        data["native"] = dict(bridge=o.sha(path),generated=o.sha(folder/"Source.swift"),engines=radar.ENGINES,
                              desk=o.DESK,swift=subprocess.check_output(["swiftc","--version"],text=True))
        low.packets.fixed.run(list(unique.values()),data,exe,fw,fn=collect)
    index = {b["feed_sha"]:b for b in data["batches"]}
    assert index.keys()==unique.keys()
    rebuilt = []
    for b in batches:
        row = deepcopy(index[b["feed_sha"]])
        row.update({k:b[k] for k in low.packets.fixed.META if k in b})
        rebuilt.append(row)
    radar.decisions(rebuilt,fw,paper.MIN_STOP_FRACTION,chain.WINDOWS)
    data.update(batches=rebuilt,validation=dict(inputs=len(unique),clips=sum("clipped" in b for b in index.values()),
                decisions=sum(b["decisions"] for b in index.values()),active=sum(len(b["rows"]) for b in index.values())))
    print(data["validation"])
    for name in chain.WINDOWS:
        print(name,Counter(r.get("skip","eligible") for b in rebuilt if b["period"]==name for r in b["rows"]))
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

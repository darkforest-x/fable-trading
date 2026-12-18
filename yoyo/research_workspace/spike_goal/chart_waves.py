"""Look for older native active plans hidden only by the latest-wave radar gate.

.venv/bin/python -m yoyo.research_workspace.spike_goal.chart_waves <directory>
Collect immutable observations, not resolved outcomes or future display coordinates.
"""
from collections import Counter
from pathlib import Path
import hashlib
import json
import subprocess
import sys

from . import capital as c
from . import chart_btc as btc
from . import chart_btc_capital as bc
from . import chart_capacity as mk
from . import chart_cloud as cf
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import depth
from . import four_hour as h
from . import four_retest as f
from . import monday_reclaim as m
from . import observe as o
from . import peers as p
from . import radar
from . import reclaim as x


def transform(body):
    for guard in ("isLiveRange","tracking"):
        key = f"                    let radar: PlaybookV3LiveRadar? = ({guard} && isLatestWave) ?"
        assert body.count(key)==1
        body = body.replace(key,"""                    if """+guard+""", !isLatestWave, st == .active, let plan {
                        RadarProbe.older.append((ann,plan))
                    }
"""+key)
    return body


def source():
    body = btc.source().replace(' where sym == "BTC-USDT-SWAP" || sym == "ETH-USDT-SWAP"','')
    body = body.replace("static func reset() {","""static var older: [(PlaybookV3Annotation,PlaybookV3TradePlan)] = []
    static func reset() {
        older.removeAll(keepingCapacity:true)""")
    body = body.replace("var observer = Observer()","""var observer = Observer()
var hidden = [[String:Any]]()
var seen = Set<String>()""")
    capture = """_ snapshot: PlaybookModelV3Snapshot) {
    let head = snapshot.liveRadar
    for (a,plan) in RadarProbe.older {
        precondition(!a.isLiveRange && a.stage == .active && a.kind == plan.kind && a.isLong == plan.isLong)
        let key = [arm,symbol,a.rangeKey,a.kind.rawValue,String(Int(a.originTime))].joined(separator:"/")
        guard snapshot.annotations.contains(a), seen.insert(key).inserted else { continue }
        precondition(a.entryTime == plan.entryTime && a.entryPrice == plan.entryPrice && plan.entryTime < at)
        let row: [String:Any] = [
            "event":key,"arm":arm,"model":a.kind.rawValue,"symbol":symbol,"side":a.isLong ? 1 : -1,
            "origin":Int(a.originTime)*1000,"msb":Int(a.msbConfirmedTime!)*1000,"close":price,
            "t":Int(at)*1000,"swept":a.factorTags.contains(a.isLong ? "-1.618" : "+1.618"),
            "reference":plan.entryPrice,"plan_time":Int(plan.entryTime)*1000,"recovery":a.isRecovery,
            "score":a.qualityScore!.score,"stop":plan.slPrice,"mid":plan.tpMidPrice,
            "target":plan.tpPrice,"older":true]
        hidden.append(row)
    }
    guard let head else {"""
    key = "_ head: PlaybookV3LiveRadar?) {\n    guard let head else {"
    assert body.count(key)==1
    body = body.replace(key,capture).replace("price,monday.liveRadar)","price,monday)")
    body = body.replace("price,snap.liveRadar)","price,snap)")
    return body.replace('["rows":observer.rows,','["hidden":hidden,"rows":observer.rows,')


def earliest(visible,older):
    by_id = {t["event"]:t for t in visible}
    assert len(by_id)==len(visible)
    for t in older:
        k = t["event"]
        if k not in by_id or t["t"]<by_id[k]["t"]:
            by_id[k] = t
    return sorted(by_id.values(),key=lambda t:(t["t"],t["event"]))


def scan(exe,fw,symbols,b,short=False):
    at = b["prefix_check" if short else "cutoff"]
    raw,expires,n = radar.payload(fw,symbols,b,at)
    args = [exe]
    if b.get("monday"):
        raw = m.strip_prices(raw)
        args.append("--monday")
    if short:
        args.append("--exhaustive")
    assert expires==b["expires"] and hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    result = json.loads(subprocess.check_output(args,input=raw))
    start = b["start"]+(0 if b.get("monday") else p.DAY)
    assert result["decisions"]==n*((at-start)//o.QUARTER)
    visible,older = result.pop("rows"),result.pop("hidden")
    expected = [f.trim(t) for t in b["rows"] if t["t"]<=at]
    order = lambda t:(t["t"],t["event"])
    assert sorted(visible,key=order)==sorted(expected,key=order)
    for t in older:
        chart.check(t)
        assert t["model"].startswith("M1-") and start<t["t"]<=at
        assert t["msb"]<=t["plan_time"] and t["arm"] in chart.ARMS
    return dict(rows=earliest(visible,older),hidden=older,verified=len(visible),
                decisions=result["decisions"],evaluated=result["evaluated"])


def main(root):
    out = root/"okx26-chart-waves.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED)
    extra = p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED)
    assert len(old["batches"])==len(extra["batches"])
    for a,b in zip(old["batches"],extra["batches"]):
        assert a["period"]==b["period"] and a["feed_sha"]==b["feed_sha"]
        a["rows"].extend(b["rows"])
    data = h.extract(old,*o.load_adapter(),bridge_source=source,scan_fn=scan,transform=transform)
    data.update(btc=bc.FEED,driver=o.sha(Path(h.__file__)),generator=o.sha(Path(__file__)),differences={})
    for name in x.WINDOWS:
        baseline = depth.index(old["batches"],name)
        updated = depth.index(data["batches"],name)
        assert baseline.keys()<=updated.keys()
        diff = {k:v for k,v in updated.items() if baseline.get(k)!=v}
        assert all(v.get("older") and (k not in baseline or v["t"]<baseline[k]["t"]) for k,v in diff.items())
        data["differences"][name] = sorted(diff)
        print(name,len(baseline),len(diff),Counter(t.get("skip","available") for t in diff.values()),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

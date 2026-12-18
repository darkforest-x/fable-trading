"""Test the M4-B BTC join key at simultaneous closes in a research Swift bridge.

.venv/bin/python -m yoyo.research_workspace.spike_goal.leader_close <directory>
Both native candle arrays end at the evaluation cutoff. No last-known substitution,
interpolation, app edit or H1 bar from after the decision is permitted.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import capital as c
from . import chart_cloud as cf
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import hour_leader as hb
from . import monday_reclaim as m
from . import observe as o
from . import peers as p
from . import radar
from . import reclaim as x


def align(body):
    """Alter only the M4-B comparison key, leaving the H1 cutoff check intact."""
    marker = "let btcIdx = btcIdxMap[nowTime]"
    assert body.count(marker)==1 and "c.time + 3600.0 > cut + 1.0" in body
    return body.replace(marker, 'let btcIdx = btcIdxMap[useOriginalOpen ? nowTime : nowCloseTime - 3600]')


def bridge():
    head = radar.BRIDGE.read_text().split("let msg = try JSONDecoder()")[0]
    body = chart.BRIDGE.read_text()
    head = head.replace("let low, high: Double","let low, high: Double?")
    a = body.index("    let wk = ")
    b = body.index("    var hour =",a)
    wk = body[a:b].replace("a.high, low: a.low","a.high!, low: a.low!")
    body = body[:a]+body[b:]
    d = body.index("        RadarProbe.reset()")
    e = body.index("        for mode in ",d)
    body = body[:d]+"        if !isMonday {\n"+wk+body[d:e]+"        }\n"+body[e:]
    body = body.replace("wk.readyTime + 900, through: msg.cut, by: 900.0",
                        "firstClose, through: msg.cut, by: interval")
    body = body.replace("3*decisions","(isMonday ? 2 : 3)*decisions")
    body = body.replace("var observer = Observer()", """
let useOriginalOpen = CommandLine.arguments.contains("--original")
let isMonday = CommandLine.arguments.contains("--monday")
let interval = exhaustive ? 900.0 : 3600.0
let firstClose = msg.start + (isMonday ? 0.0 : 86400.0) + interval
precondition(msg.start.truncatingRemainder(dividingBy: 3600) == 0)
var observer = Observer()""")
    assert "wk.readyTime" not in body
    return head+body


def scan(exe,fw,symbols,b,short=False,control=False):
    stamp = b["prefix_check"] if short else b["cutoff"]
    raw,expires,n = radar.payload(fw,symbols,b,stamp)
    args = [exe]
    if b.get("monday"):
        raw = m.strip_prices(raw)
        args.append("--monday")
    if short:
        args.append("--exhaustive")
    if control:
        args.append("--original")
    expected = b["clip_sha" if short else "feed_sha"]
    assert hashlib.sha256(raw).hexdigest()==expected and expires==b["expires"]
    result = json.loads(subprocess.check_output(args,input=raw))
    step = o.QUARTER if short else radar.HOUR
    start = b["start"]+(0 if b.get("monday") else p.DAY)
    assert result["decisions"] == (n-1)*((stamp-start)//step)
    for t in result["rows"]:
        chart.check(t)
        if t["model"]=="M4-B":
            assert not control and t["t"]==t["msb"] and t["t"]%radar.HOUR==0
            assert not b.get("monday") or t["arm"]!="V3"
    return result


def observations(rows):
    return [r for r in rows if r["model"]=="M4-B"]


def verify(b,result):
    # Fast mode visits only simultaneous closes. Prior unrelated activations
    # may first have been visible on an earlier, non-hourly quarter.
    original = {t["event"]:t for t in b["rows"]}
    assert not observations(b["rows"])
    for row in result["rows"]:
        if row["model"]=="M4-B":
            continue
        old = original[row["event"]]
        assert old["t"]<=row["t"]
        if old["t"]==row["t"]:
            for field in ("close","model","msb","origin","score","reference","plan_time","mid","stop","target"):
                assert row.get(field)==old.get(field)

def extract(source,build,fw,paper):
    unique = {b["feed_sha"]:b for b in source["batches"]}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        path = root/"main.swift"
        path.write_text(bridge())
        exe = radar.compile_native(build,root,depth=True,bridge=path,transform=align)
        meta = dict(bridge=o.sha(path),generated=o.sha(root/"Source.swift"),engines=radar.ENGINES,
                    swift=subprocess.check_output(["swiftc","--version"],text=True))
        def job(b):
            result = scan(exe,fw,source["symbols"],b)
            verify(b,result)
            items = observations(result["rows"])
            if b.get("prefix_check"):
                test = scan(exe,fw,source["symbols"],b,True)
                assert observations(test["rows"])==[r for r in items if r["t"]<=b["prefix_check"]]
                old = scan(exe,fw,source["symbols"],b,True,True)
                assert [(r["event"],r["t"]) for r in old["rows"]]==[
                    (r["event"],r["t"]) for r in b["rows"] if r["t"]<=b["prefix_check"]]
            return dict(rows=items,checks=result["decisions"],evaluated=result["evaluated"],
                        unchanged=len(result["rows"])-len(items))
        with ThreadPoolExecutor(max_workers=3) as pool:
            index = {}
            for key,result in zip(unique,pool.map(job,unique.values())):
                index[key]=result
                if len(index)%15==0:
                    print(len(index),len(unique),flush=True)
    batches = []
    for b in source["batches"]:
        record = {k:v for k,v in b.items() if k not in ("rows","clocks","steps","decisions","evaluated")}
        batches.append(dict(record,**deepcopy(index[b["feed_sha"]])))
    radar.decisions(batches,fw,paper.MIN_STOP_FRACTION,x.WINDOWS)
    stats = dict(inputs=len(index),clips=sum(bool(b.get("prefix_check")) for b in unique.values()),
                 evaluated=sum(v["evaluated"] for v in index.values()),
                 prior=sum(v["unchanged"] for v in index.values()))
    return dict(source,batches=batches),meta,stats


def main(root):
    out = root/"okx26-leader-close.json.gz"
    if out.exists():
        raise FileExistsError(out)
    source = p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED)
    data,meta,stats = extract(source,*o.load_adapter())
    print("verified",stats,flush=True)
    result = hb.run(data,[cm.FEED],False)
    result.update(native=meta,validation=stats,observations=data["batches"])
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

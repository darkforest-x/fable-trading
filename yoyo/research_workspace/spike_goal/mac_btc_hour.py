"""Include the direct BTC H1 chart without adding a synthetic weekly overview.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_btc_hour <directory>
"""
from pathlib import Path
import hashlib
import json
import subprocess
import sys

from . import mac_monday_hour as hour
from . import observe as o
from . import peers as p
from . import radar

BTC = "BTC-USDT-SWAP"


def source():
    text = radar.BRIDGE.read_text()
    field = "    let low, high: Double"
    loop = 'where sym != "BTC-USDT-SWAP"'
    assert text.count(field)==text.count(loop)==1
    text = text.replace(field,field+"?").replace(loop,loop.replace("!=","=="))
    start = text.index("    let wk = V19WeekRange")
    end = text.index("        let h = closed",start)
    text = text[:start]+"""    let mondayOnly = msg.cut <= msg.start + 86400
    precondition(mondayOnly == (a.low == nil) && mondayOnly == (a.high == nil))
    let ready = msg.start + (mondayOnly ? 0.0 : 86400.0)
    for cut in stride(from: ready + 3600, through: msg.cut, by: 3600.0) {
"""+text[end:]
    start = text.index("        func v3(")
    end = text.index("        let modes:",start)
    body = "".join("    "+line for line in text[start:end].splitlines(True))
    return text[:start]+"""        if let low = a.low, let high = a.high {
            precondition(cut > msg.start + 86400)
            let wk = V19WeekRange(weekKey: msg.week, startTime: msg.start, readyTime: msg.start + 86400,
                                  expiresTime: msg.expires, high: high, low: low)
"""+body+"        }\n"+text[end:]


def clocks(b,cut):
    ready = b["start"] if b.get("monday") else b["start"]+p.DAY
    assert ready<cut<=b["cutoff"] and (cut<=b["start"]+p.DAY)==bool(b.get("monday"))
    arms = hour.four.ARMS if b.get("monday") else ("V3",*hour.four.ARMS)
    return {arm:(cut-ready)//radar.HOUR for arm in arms}


def scan(exe,fw,symbols,b,cut):
    expected = clocks(b,cut)
    assert symbols[0]==BTC and BTC not in b["missing"]
    packet,expires,n = radar.payload(fw,symbols,b,cut)
    if b.get("monday"):
        packet = hour.h.h.mon.strip_prices(packet)
    assert expires==b["expires"] and n==len(symbols)-len(b["missing"])
    assert hashlib.sha256(packet).hexdigest()==b["feed_sha" if cut==b["cutoff"] else "clip_sha"]
    raw = json.loads(subprocess.check_output([exe,"--compare","--depth","--quarters"],input=packet))
    for arm,total in expected.items():
        assert sum(v for k,v in raw["clocks"].items() if k.startswith(arm+"/"))==total
    assert all(key.split("/")[0] in expected for key in raw["clocks"])
    return raw


def collect(exe,fw,symbols,b):
    full = scan(exe,fw,symbols,b,b["cutoff"])
    meta = {k:b[k] for k in hour.h.runner.META if k in b}
    if at:=b.get("prefix_check"):
        meta["clipped"] = hour.h.prefix(full,scan(exe,fw,symbols,b,at),at)
    rows = hour.h.quarter.merge(full["expanded"],full["early"])
    ready = b["start"]+(0 if b.get("monday") else p.DAY)
    assert all(ready<r["t"]<=b["cutoff"] and r["symbol"]==BTC and r["model"]!="M2-D"
               and r["arm"] in clocks(b,b["cutoff"]) for r in rows)
    return dict(meta,rows=rows,clocks=full["clocks"],history_checks=full["history_checks"])


if __name__=="__main__":
    data,jobs = hour.schedule()
    data["sources"][Path(__file__).name] = o.sha(Path(__file__))
    hour.run(Path(sys.argv[1]),"mac-btc-hour",data,jobs,source(),collect)

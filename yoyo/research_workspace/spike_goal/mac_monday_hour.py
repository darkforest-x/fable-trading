"""Check the Monday H1 gap without giving the Swift bridge a weekly range.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_monday_hour <directory>
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_four_structures as four
from . import mac_hour_pool as h
from . import observe as o
from . import peers as p
from . import radar


def source():
    text = radar.BRIDGE.read_text()
    fields = "    let low, high: Double"
    assert text.count(fields)==1
    text = text.replace(fields,"")
    start = text.index("    let wk = V19WeekRange")
    end = text.index("        let h = closed",start)
    loop = "    for cut in stride(from: msg.start + 3600, through: msg.cut, by: 3600.0) {\n"
    text = text[:start]+loop+text[end:]
    start = text.index("        func v3(")
    end = text.index("        let modes:",start)
    text = text[:start]+text[end:]
    assert not any(k in text for k in ("V19WeekRange","a.high","a.low","wk.","v3(","PlaybookModelV3Engine"))
    return text


def schedule():
    early,original,_ = h.inputs()
    late = p.archive(four.LATE/"okx26-four-retest.json.gz",four.history.fc.FEED)
    assert all(early[k]==late[k] for k in ("symbols","minimum_stop","first"))
    windows = dict(early["windows"],**late["windows"])
    assert {k:tuple(v) for k,v in windows.items()}==chain.WINDOWS
    native = original["sources"]
    assert native["bridge"]==o.sha(radar.BRIDGE) and native["desk"]==o.DESK
    assert native["version"]==subprocess.check_output(["swiftc","--version"],text=True)
    data = {k:early[k] for k in ("minimum_stop","first","symbols")}
    data.update(inputs=[*h.INPUTS,four.history.fc.FEED],period="1H",windows=windows,native=native,batches=[],
                sources={v.name:o.sha(v) for v in map(Path,[__file__,h.__file__,h.runner.__file__,h.h.mon.__file__,
                             h.quarter.__file__,radar.__file__,four.__file__,chain.__file__])})
    return data,early["batches"]+late["batches"]


def scan(exe,fw,symbols,b,cut):
    assert b["monday"] and b["start"]<cut<=b["cutoff"]<=b["start"]+p.DAY
    packet,expires,n = radar.payload(fw,symbols,b,cut)
    packet = h.h.mon.strip_prices(packet)
    assert expires==b["expires"] and n==len(symbols)-len(b["missing"])
    assert hashlib.sha256(packet).hexdigest()==b["feed_sha" if cut==b["cutoff"] else "clip_sha"]
    raw = json.loads(subprocess.check_output([exe,"--compare","--depth","--quarters"],input=packet))
    for arm in four.ARMS:
        assert sum(v for k,v in raw["clocks"].items() if k.startswith(arm+"/"))==(n-1)*((cut-b["start"])//radar.HOUR)
    assert all(k.split("/")[0] in four.ARMS for k in raw["clocks"])
    return raw


def collect(exe,fw,symbols,b):
    full = scan(exe,fw,symbols,b,b["cutoff"])
    meta = {k:b[k] for k in h.runner.META if k in b}
    if at:=b.get("prefix_check"):
        meta["clipped"] = h.prefix(full,scan(exe,fw,symbols,b,at),at)
    rows = h.quarter.merge(full["expanded"],full["early"])
    assert all(b["start"]<r["t"]<=b["cutoff"] and r["arm"] in four.ARMS and r["symbol"]!=symbols[0]
               and r["model"]!="M2-D" for r in rows)
    return dict(meta,rows=rows,clocks=full["clocks"],history_checks=full["history_checks"])


def run(root,slug,data,jobs,body,worker):
    path = root/("okx26-"+slug+".json.gz")
    if path.exists():
        raise FileExistsError(path)
    build,fw,paper = o.load_adapter()
    assert data["minimum_stop"]==paper.MIN_STOP_FRACTION
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        bridge = tmp/"main.swift"
        bridge.write_text(body)
        data["bridge"] = o.sha(bridge)
        exe = radar.compile_native(build,tmp,depth=True,quarters=True,bridge=bridge)
        assert o.sha(tmp/"Source.swift")==data["native"]["generated"]
        h.runner.run(jobs,data,exe,fw,fn=worker)
    radar.decisions(data["batches"],fw,data["minimum_stop"],chain.WINDOWS)
    for name in chain.WINDOWS:
        batches = [b for b in data["batches"] if b["period"]==name]
        print(name,len(batches),sum(b.get("clipped",0) for b in batches),
              sum("levels" in r and r["model"]!="M2-D" for b in batches for r in b["rows"]),flush=True)
    with path.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    data,jobs = schedule()
    run(Path(sys.argv[1]),"mac-monday-hour",data,[b for b in jobs if b.get("monday")],source(),collect)

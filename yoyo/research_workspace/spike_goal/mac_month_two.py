"""Recover H12 monthly M2-A plans on the exact Mac M4-A observation feed.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_month_two <directory>
Rebuild the same OHLC and first-week inputs and compare prior M4-A outputs.
Only M2-A plans enter the separate execution schedule.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_eight_month as eight
from . import mac_middle_month as history
from . import mac_month_four as old
from . import observe as o
from . import peers as p
from . import radar

STEP = old.STEP
BASE = history.FILE.parent/"okx26-mac-month-four.json.gz"
PIN = history.twelve.DIGEST
scan = eight.scope.scoped(eight.scan,history=old.history,clipped=old.clipped,STEP=STEP)


def source():
    text = old.source()
    gate = "where pair.1.kind == .m4a {"
    assert text.count(gate)==1
    return text.replace(gate,"where pair.1.kind == .m4a || pair.1.kind == .m2a {")


def separate(now,prior):
    """Preserve rank, first occurrence and all M4-A witnesses before splitting."""
    for key in ("sha","month","ready","until","clocks","checked","anchors","missing"):
        assert now[key]==prior[key],key
    assert [r for r in now["rows"] if r["model"]=="M4-A"]==prior["rows"]
    assert all(r["model"] in ("M4-A","M2-A") and r["side"]==1 for r in now["rows"])
    return dict(now,rows=[r for r in now["rows"] if r["model"]=="M2-A"])


def main(root):
    out = root/"okx26-mac-month-two.json.gz"
    if out.exists():
        raise FileExistsError(out)
    before = p.archive(BASE,PIN)
    assert before["period"]=="12H" and before["native"]["engines"]==radar.ENGINES
    assert {k:tuple(v) for k,v in before["windows"].items()}==chain.WINDOWS
    for f in map(Path,[old.__file__,old.BRIDGE,old.mac.TAB,radar.__file__,radar.BRIDGE,old.month.__file__]):
        assert before["sources"][f.name]==o.sha(f)
    build,fw,paper = o.load_adapter()
    assert before["minimum_stop"]==paper.MIN_STOP_FRACTION
    symbols = before["symbols"]
    first = old.capacity.peers(fw,symbols)
    for s in symbols:
        with fw.connect(o.RUNTIME,s) as db:
            first[s]["12H"] = db.execute("SELECT MIN(t) FROM candles WHERE period='12H'").fetchone()[0]
    assert first==before["first"]
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        bridge = folder/"main.swift"
        bridge.write_text(source())
        exe = radar.compile_native(build,folder,depth=True,bridge=bridge)
        native = dict(engines=radar.ENGINES,desk=o.DESK,generated=o.sha(folder/"Source.swift"),
                      bridge=o.sha(bridge),version=subprocess.check_output(["swiftc","--version"],text=True))
        assert native["generated"]==before["native"]["generated"]
        with ThreadPoolExecutor(max_workers=3) as workers:
            packets = list(workers.map(lambda job:scan(exe,fw,symbols,first,job),old.months(chain.WINDOWS)))
    assert len(packets)==len(before["packets"])
    keep = [separate(now,prior) for now,prior in zip(packets,before["packets"])]
    batches,missing = old.schedule(keep,chain.WINDOWS,first)
    radar.decisions(batches,fw,paper.MIN_STOP_FRACTION,windows=chain.WINDOWS)
    shared,stats = {},Counter()
    for b in batches:
        for r in b["rows"]:
            base = {k:v for k,v in r.items() if k!="expires"}
            assert shared.setdefault(r["event"],base)==base
            stats[r.get("skip","ready")] += 1
    print(len(packets),sum(v["clocks"] for v in packets),sum(v["clocks_checked"] for v in packets),
          len(shared),stats,len(missing),flush=True)
    sources = {f.name:o.sha(f) for f in map(Path,[__file__,old.__file__,old.BRIDGE,old.mac.TAB,
        eight.__file__,eight.scope.__file__,history.__file__,radar.__file__,radar.BRIDGE,old.capacity.__file__,
        old.month.__file__,chain.__file__,o.__file__,c.__file__])}
    result = dict(symbols=symbols,first=first,native=native,sources=sources,inputs=[PIN],windows=chain.WINDOWS,
                  batches=batches,packets=packets,minimum_stop=paper.MIN_STOP_FRACTION,missing=missing,period="12H")
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

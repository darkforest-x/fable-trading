"""Observe the Mac H8 V3 monthly-first-week chart at actual completed closes.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_eight_month <directory>
Use the same checked-in desktop aggregator on H4 data, with independent OHLC
checks against hourly history. The first-week benchmark and trade expiry
remain separate clocks as in the H12 observer.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import capacity
from . import mac_half_follow as scope
from . import mac_month_four as old
from . import observe as o
from . import peers as p
from . import radar

STEP = 8*old.H
BRIDGE = radar.BRIDGE.with_name("MacEightMonth.swift")
MONITOR = old.mac.TAB.parent.parent/"Core"/"MonitorModels.swift"
PIN = "6f0108c74a89103be709f275d661c28340afc1c05a8c9427588051ba1fd661f5"
months = scope.scoped(old.months,STEP=STEP)


def source():
    assert o.sha(MONITOR)==PIN
    text = MONITOR.read_text()
    start = text.index("enum CandleAggregator {")
    aggregator = text[start:text.index("\n}",start)+2]
    prefix = radar.BRIDGE.read_text().split("let msg = try JSONDecoder()")[0]
    return prefix+aggregator+"\n"+BRIDGE.read_text()


def aggregate(four,hours):
    """Only consecutive complete UTC pairs. Independently check all eight child OHLCs."""
    assert len(four)%2==0 and len(hours)==len(four)*4
    result = []
    for j in range(0,len(four),2):
        a,b = four[j:j+2]
        at = a[0]
        assert at%STEP==0 and b[0]==at+STEP//2
        assert not result or result[-1][0]+STEP==at
        group = hours[j*4:j*4+8]
        assert all(r[0]==at+i*old.H for i,r in enumerate(group))
        for v,g in ((a,group[:4]),(b,group[4:])):
            assert v[:5]==(g[0][0],g[0][1],max(x[2] for x in g),min(x[3] for x in g),g[-1][4])
        result.append((at,a[1],max(a[2],b[2]),min(a[3],b[3]),b[4],a[5]+b[5]))
    return result


def history(fw,sym,w,until,earliest):
    left = ((capacity.warm_starts(w["start_ms"])["4H"]+STEP-1)//STEP)*STEP
    if max(earliest[k] for k in ("4H","1H"))>left:
        return None
    with fw.connect(o.RUNTIME,sym) as db:
        four = fw._read(db,sym,"4H",4*old.H,left,until)
        hours = fw._read(db,sym,"1H",old.H,left,until)
    bars = aggregate(four,hours)
    assert bars[0][0]==left and bars[-1][0]+STEP==until
    return dict(bars=old.candles(bars),four=old.candles(four),anchor=old.anchor(hours,w)),hours


def clipped(msg,cut):
    """Retain only H8 decisions and matching closed constituents."""
    assert cut%28800==0
    result = old.clipped(msg,cut)
    for sym,rec in result["book"].items():
        rec["bars"] = [v for v in msg["book"][sym]["bars"] if v["time"]+28800<=cut]
        assert len(rec["bars"])*2==len(rec["four"])
    return result


def scan(exe,fw,symbols,first,job):
    w,until = job
    book,missing,btc = {},[],None
    for sym in symbols:
        item = history(fw,sym,w,until,first[sym])
        if item is None:
            missing.append(sym)
            continue
        book[sym],hours = item
        if sym=="BTC-USDT-SWAP":
            btc = old.candles(hours)
    assert btc is not None
    msg = dict(book=book,btc=btc,until=until//1000)
    result = old.invoke(exe,msg)
    start = (w["ready_ms"]//STEP+1)*STEP
    n = (until-start)//STEP+1
    assert result["clocks"]==len(book)*n
    stamps = {r["t"] for r in result["rows"]}
    cut = max((v for v in stamps if v<until),default=start+((n-1)//2)*STEP)
    check = old.invoke(exe,clipped(msg,cut//1000))
    assert check["clocks"]==((cut-start)//STEP+1)*len(book)
    assert check["rows"]==[r for r in result["rows"] if r["t"]<=cut]
    for r in result["rows"]:
        assert r["arm"]=="V3" and r["model"]!="M2-D" and r["side"] in (-1,1)
        assert start<=r["t"]<=until and r["t"]%STEP==r["origin"]%STEP==0
        assert w["ready_ms"]<=r["origin"]<r["t"] and r["event"].split("/")[2]==w["month"]
        assert r.get("msb",0)<=r["t"]
    return dict(result,month=w["month"],ready=w["ready_ms"],until=until,missing=missing,
                checked=sum(len(a["bars"]) for a in book.values()),clip=check["sha"],
                cut=cut,clocks_checked=check["clocks"],anchors={s:a["anchor"] for s,a in book.items()})


def main(root):
    out = root/"okx26-mac-eight-month.json.gz"
    if out.exists():
        raise FileExistsError(out)
    template = p.archive(old.five.LATE/"okx26-structure-five.json.gz",old.five.FEED)
    build,fw,paper = o.load_adapter()
    assert o.sha(old.mac.TAB)==old.mac.TAB_SHA and paper.MIN_STOP_FRACTION==template["minimum_stop"]
    assert MONITOR==build.CORE/"MonitorModels.swift"
    symbols = template["symbols"]
    first = capacity.peers(fw,symbols)
    assert first==template["first"]
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        bridge = folder/"main.swift"
        bridge.write_text(source())
        exe = radar.compile_native(build,folder,depth=True,bridge=bridge)
        native = dict(engines=radar.ENGINES,desk=o.DESK,generated=o.sha(folder/"Source.swift"),
                      bridge=o.sha(bridge),version=subprocess.check_output(["swiftc","--version"],text=True))
        with ThreadPoolExecutor(max_workers=3) as workers:
            packets = list(workers.map(lambda job:scan(exe,fw,symbols,first,job),months(chain.WINDOWS)))
    batches,missing = old.schedule(packets,chain.WINDOWS,first)
    radar.decisions(batches,fw,paper.MIN_STOP_FRACTION,windows=chain.WINDOWS)
    shared = {}
    for b in batches:
        for r in b["rows"]:
            base = {k:v for k,v in r.items() if k!="expires"}
            assert shared.setdefault(r["event"],base)==base
    results = Counter(r.get("skip","ready") for b in batches for r in b["rows"])
    print(len(packets),sum(v["clocks"] for v in packets),sum(v["checked"] for v in packets),
          sum(v["clocks_checked"] for v in packets),len(shared),results,len(missing),flush=True)
    sources = {f.name:o.sha(f) for f in map(Path,[__file__,BRIDGE,MONITOR,old.mac.TAB,radar.BRIDGE,radar.__file__,
        old.__file__,scope.__file__,capacity.__file__,old.month.__file__,chain.__file__,o.__file__,c.__file__])}
    result = dict(symbols=symbols,first=first,native=native,sources=sources,inputs=[old.five.FEED],windows=chain.WINDOWS,
                  batches=batches,packets=packets,minimum_stop=paper.MIN_STOP_FRACTION,missing=missing,period="8H")
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

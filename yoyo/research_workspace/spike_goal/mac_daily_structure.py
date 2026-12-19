"""Capture Mac daily V4.2 original live plans at their first completed UTC close.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_daily_structure <directory>
Use unpinned full daily histories, existing desk H4 and BTC warmups, and both
native reaction modes. The weekly trading horizon is unrelated to box expiry.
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
from . import mac_month_four as old
from . import observe as o
from . import peers as p
from . import radar

STEP = p.DAY
BRIDGE = radar.BRIDGE.with_name("MacDailyStructure.swift")
START = min(a for a,b in chain.WINDOWS.values())
END = max(b for a,b in chain.WINDOWS.values())


def audit(days,hours,start):
    """Audit all full constituent days. Preserve native values and flag pre-study differences."""
    assert len(hours)==24*len(days)
    mismatches = []
    for i,row in enumerate(days):
        part = hours[24*i:24*(i+1)]
        at = row[0]
        assert at%STEP==0 and all(v[0]==at+j*old.H for j,v in enumerate(part))
        hourly = [part[0][1],max(v[2] for v in part),min(v[3] for v in part),part[-1][4]]
        if list(row[1:5])!=hourly:
            if at+STEP>=start:
                raise ValueError(f"Daily and hourly sources disagree in the study at {at}")
            mismatches.append(dict(time=at,daily=row[1:5],hourly=hourly))
    return mismatches


def clipped(msg,cut):
    assert cut%86400==0 and msg["first"]<=cut<=msg["end"]
    out = dict(msg,end=cut)
    for k,step in (("days",86400),("four",14400),("btc",3600)):
        out[k] = [r for r in msg[k] if r["time"]+step<=cut]
        assert out[k][-1]["time"]+step==cut
    return out


def scan(exe,fw,s,first,btc):
    since = first[s]
    with fw.connect(o.RUNTIME,s) as db:
        left = db.execute("SELECT MIN(t) FROM candles WHERE period='1D'").fetchone()[0]
        assert left is not None and left%STEP==0
        complete = (max(left,since["1H"])+STEP-1)//STEP*STEP
        days = fw._read(db,s,"1D",STEP,left,END)
        hours = fw._read(db,s,"1H",old.H,complete,END)
        four = fw._read(db,s,"4H",4*old.H,max(since["4H"],capacity.warm_starts(START)["4H"]),END)
    pre = (complete-left)//STEP
    diffs = audit(days[pre:],hours,START)
    first_cut = max(START,complete+STEP,(since["4H"]//STEP+1)*STEP)
    msg = dict(symbol=s,days=old.candles(days),four=old.candles(four),btc=btc,
               first=first_cut//1000,end=END//1000)
    out = old.invoke(exe,msg)
    assert out["clocks"]==2*((END-first_cut)//STEP+1)
    cut = first_cut+((END-first_cut)//STEP//2)*STEP
    check = old.invoke(exe,clipped(msg,cut//1000))
    assert check["clocks"]==2*((cut-first_cut)//STEP+1)
    for key in ("rows","trace"):
        assert check[key]==[r for r in out[key] if r["t"]<=cut]
    for r in out["rows"]:
        assert r["arm"] in ("V4.2","V4.2-both") and r["symbol"]==s
        assert r["t"]%STEP==r["origin"]%STEP==0 and r["origin"]<r["t"]<=END
        assert r.get("msb",0)<=r["t"] and r["model"]!="M2-D"
    print(s,out["clocks"],len(out["rows"]),len(diffs),flush=True)
    return dict(out,symbol=s,first_day=left,first_cut=first_cut,unchecked=pre,differences=diffs,
                checked=len(days)-pre,clip=check["sha"],cut=cut,clocks_checked=check["clocks"])


def main(root):
    out = root/"okx26-mac-daily-structure.json.gz"
    if out.exists():
        raise FileExistsError(out)
    template = p.archive(old.five.LATE/"okx26-structure-five.json.gz",old.five.FEED)
    build,fw,paper = o.load_adapter()
    assert o.sha(old.mac.TAB)==old.mac.TAB_SHA and paper.MIN_STOP_FRACTION==template["minimum_stop"]
    symbols = template["symbols"]
    first = capacity.peers(fw,symbols)
    assert first==template["first"]
    with fw.connect(o.RUNTIME,"BTC-USDT-SWAP") as db:
        btc = old.candles(fw._read(db,"BTC-USDT-SWAP","1H",old.H,capacity.warm_starts(START)["1H"],END))
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        bridge = folder/"main.swift"
        bridge.write_text(radar.BRIDGE.read_text().split("let msg = try JSONDecoder()")[0]+BRIDGE.read_text())
        exe = radar.compile_native(build,folder,depth=True,bridge=bridge)
        native = dict(engines=radar.ENGINES,desk=o.DESK,generated=o.sha(folder/"Source.swift"),
                      bridge=o.sha(bridge),version=subprocess.check_output(["swiftc","--version"],text=True))
        with ThreadPoolExecutor(max_workers=3) as workers:
            packets = list(workers.map(lambda s:scan(exe,fw,s,first,btc),symbols))
    batches,missing = old.schedule(packets,chain.WINDOWS,first)
    batches.sort(key=lambda b:(b["period"],b["start"]))
    radar.decisions(batches,fw,paper.MIN_STOP_FRACTION,windows=chain.WINDOWS)
    shared = {}
    for b in batches:
        for r in b["rows"]:
            base = {k:v for k,v in r.items() if k!="expires"}
            assert shared.setdefault(r["event"],base)==base
    print(len(shared),Counter(r.get("skip","ready") for b in batches for r in b["rows"]),len(missing))
    sources = {f.name:o.sha(f) for f in map(Path,[__file__,BRIDGE,old.mac.TAB,radar.BRIDGE,radar.__file__,
        old.__file__,old.pace.__file__,capacity.__file__,chain.__file__,o.__file__,c.__file__])}
    result = dict(symbols=symbols,first=first,native=native,sources=sources,inputs=[old.five.FEED],windows=chain.WINDOWS,
                  batches=batches,packets=packets,minimum_stop=paper.MIN_STOP_FRACTION,missing=missing,period="1D")
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

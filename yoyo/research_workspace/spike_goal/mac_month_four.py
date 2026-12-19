"""Observe only the existing H12 V3 M4-A radar under completed NY monthly anchors.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_month_four <directory>
Use UTC H12 candles from the native store and H1 anchors from the backend
calendar. Never use a partial first week, incomplete H12 candle or next quote
as a feature. The shared account still imposes its own weekly deadline.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from yoyo.monitor import month_first_week_1618 as month
from . import after_m1 as chain
from . import capital as c
from . import capacity
from . import chart_mac_half as mac
from . import mac_five_pool as five
from . import mac_goal_pace as pace
from . import observe as o
from . import peers as p
from . import radar

H = radar.HOUR
STEP = 12*H
BRIDGE = radar.BRIDGE.with_name("MacMonthFour.swift")


def source():
    prefix = radar.BRIDGE.read_text().split("let msg = try JSONDecoder()")[0]
    return prefix+BRIDGE.read_text()


def months(windows):
    """Generate one continuous scan, including prior-month context at each boundary."""
    start = min(a for a,b in windows.values())
    end = max(b for a,b in windows.values())
    w = month.month_window(start-40*p.DAY)
    while w["ready_ms"]<end:
        following = month.month_window(w["expires_ms"])
        until = (min(end,following["ready_ms"])-1)//STEP*STEP
        if until>=start and until>w["ready_ms"]:
            yield w,until
        w = following


def anchor(rows,window):
    """Only the first full NY week of completed H1 highs and lows, including DST."""
    raw = [dict(t=t,h=h,l=l) for t,_,h,l,_,_ in rows if window["start_ms"]<=t<window["ready_ms"]]
    data = month.make_anchor(raw,window,window["ready_ms"])
    assert data["state"]=="ready" and len(raw)==window["expected_1h_bars"]
    assert data["high"]==max(v["h"] for v in raw) and data["low"]==min(v["l"] for v in raw)
    return {k:data[k] for k in ("month","start_ms","ready_ms","expires_ms","high","low","upper","lower")}


def candles(rows):
    return [dict(time=t//1000,open=a,high=h,low=l,close=z,volume=v,confirmed=True,first_week=False)
            for t,a,h,l,z,v in rows]


def history(fw,sym,w,until,earliest):
    # Keep the desk's 50-day H4 history, aligned to a whole H12 opening.
    left = ((capacity.warm_starts(w["start_ms"])["4H"]+STEP-1)//STEP)*STEP
    if max(earliest[k] for k in ("12H","4H","1H"))>left:
        return None
    with fw.connect(o.RUNTIME,sym) as db:
        bars = fw._read(db,sym,"12H",STEP,left,until)
        four = fw._read(db,sym,"4H",4*H,left,until)
        hours = fw._read(db,sym,"1H",H,left,until)
    for j,row in enumerate(bars):
        part = hours[j*12:(j+1)*12]
        assert row[:5]==(part[0][0],part[0][1],max(r[2] for r in part),min(r[3] for r in part),part[-1][4]),(sym,row)
    payload = dict(bars=candles(bars),four=candles(four),anchor=anchor(hours,w))
    return payload,hours


def clipped(data,cut):
    """Independently truncate all native inputs before the next close."""
    def through(rows,step):
        return [r for r in rows if r["time"]+step<=cut]
    book = {s:dict(bars=through(a["bars"],43200),four=through(a["four"],14400),anchor=a["anchor"])
            for s,a in data["book"].items()}
    return dict(book=book,btc=through(data["btc"],3600),until=cut)


def invoke(exe,msg):
    raw = json.dumps(msg,separators=(",",":"),allow_nan=False).encode()
    value = json.loads(subprocess.check_output([exe],input=raw))
    return dict(value,sha=hashlib.sha256(raw).hexdigest())


def scan(exe,fw,symbols,first,job):
    w,until = job
    book,missing,btc = {},[],None
    for s in symbols:
        data = history(fw,s,w,until,first[s])
        if data is None:
            missing.append(s)
            continue
        book[s],hours = data
        if s=="BTC-USDT-SWAP":
            btc = candles(hours)
    assert btc is not None
    msg = dict(book=book,btc=btc,until=until//1000)
    result = invoke(exe,msg)
    start = (w["ready_ms"]//STEP+1)*STEP
    count = (until-start)//STEP+1
    assert result["clocks"]==len(book)*count
    stamps = {r["t"] for r in result["rows"]}
    cut = max(stamps) if stamps else start+(count//2)*STEP
    check = invoke(exe,clipped(msg,cut//1000))
    assert check["clocks"]==((cut-start)//STEP+1)*len(book)
    assert check["rows"]==[r for r in result["rows"] if r["t"]<=cut]
    for r in result["rows"]:
        assert r["model"]=="M4-A" and r["arm"]=="V3" and r["side"]==1
        assert start<=r["t"]<=until and r["t"]%STEP==0 and r["origin"]%STEP==0
        assert w["ready_ms"]<=r["origin"]<r["t"] and r["event"].split("/")[2]==w["month"]
    return dict(result,month=w["month"],ready=w["ready_ms"],until=until,missing=missing,
                checked=sum(len(a["bars"]) for a in book.values()),clip=check["sha"],
                cut=cut,clocks_checked=check["clocks"],anchors={s:a["anchor"] for s,a in book.items()})


def schedule(records,windows,first):
    """Split only after finding the first active radar; maintain the prior NY weekly deadline."""
    batches,missing = {},[]
    for name,(start,end) in windows.items():
        for record in records:
            for row in record["rows"]:
                t = row["t"]
                if not start<=t<end:
                    continue
                week = pace.week_window(t)
                if row["symbol"] not in capacity.available(first,week["start"]):
                    missing.append([name,row["event"]])
                    continue
                key = name,week["week"]
                b = batches.setdefault(key,dict(period=name,week=week["week"],start=week["start"],
                                                 expires=week["expires"],rows=[]))
                b["rows"].append(dict(row))
    return list(batches.values()),missing


def main(root):
    out = root/"okx26-mac-month-four.json.gz"
    if out.exists():
        raise FileExistsError(out)
    template = p.archive(five.LATE/"okx26-structure-five.json.gz",five.FEED)
    build,fw,paper = o.load_adapter()
    assert o.sha(mac.TAB)==mac.TAB_SHA and paper.MIN_STOP_FRACTION==template["minimum_stop"]
    symbols = template["symbols"]
    first = capacity.peers(fw,symbols)
    assert first==template["first"]
    for s in symbols:
        with fw.connect(o.RUNTIME,s) as db:
            first[s]["12H"] = db.execute("SELECT MIN(t) FROM candles WHERE period='12H'").fetchone()[0]
        assert first[s]["12H"] is not None
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        bridge = folder/"main.swift"
        bridge.write_text(source())
        exe = radar.compile_native(build,folder,depth=True,bridge=bridge)
        native = dict(engines=radar.ENGINES,desk=o.DESK,generated=o.sha(folder/"Source.swift"),
                      bridge=o.sha(bridge),version=subprocess.check_output(["swiftc","--version"],text=True))
        with ThreadPoolExecutor(max_workers=3) as workers:
            packets = list(workers.map(lambda job:scan(exe,fw,symbols,first,job),months(chain.WINDOWS)))
    batches,missing = schedule(packets,chain.WINDOWS,first)
    radar.decisions(batches,fw,paper.MIN_STOP_FRACTION,windows=chain.WINDOWS)
    shared = {}
    for b in batches:
        for r in b["rows"]:
            base = {k:v for k,v in r.items() if k!="expires"}
            assert shared.setdefault(r["event"],base)==base
    results = Counter(r.get("skip","ready") for b in batches for r in b["rows"])
    print(len(packets),sum(v["clocks"] for v in packets),sum(v["checked"] for v in packets),
          sum(v["clocks_checked"] for v in packets),len(shared),results,len(missing),flush=True)
    sources = {f.name:o.sha(f) for f in map(Path,[__file__,BRIDGE,mac.TAB,radar.BRIDGE,radar.__file__,
        five.__file__,capacity.__file__,month.__file__,chain.__file__,o.__file__,c.__file__,pace.__file__])}
    result = dict(symbols=symbols,first=first,native=native,sources=sources,inputs=[five.FEED],windows=chain.WINDOWS,
                  batches=batches,packets=packets,minimum_stop=paper.MIN_STOP_FRACTION,missing=missing,period="12H")
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Capture visible 12H structure recovery watches from the Mac chart.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_twelve_watch <directory>
The daily observer and the H12 observer share the same pinned Swift probe.
Full-history source bars and all auxiliary streams are sliced at each close.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_daily_watch as watch
from . import observe as o
from . import peers as p
from . import radar

STEP = 12*radar.HOUR
daily = watch.daily


def source():
    body = watch.source()
    assert body.count(".d1")==8 and body.count("86400")==1
    return body.replace(".d1",".h12").replace("86400","43200")


def audit(rows,hours):
    """Keep native pre-study prices and expose each historical disagreement."""
    assert len(hours)==12*len(rows)
    diffs = []
    for i,r in enumerate(rows):
        t = r[0]
        q = hours[i*12:(i+1)*12]
        assert t%STEP==0 and all(v[0]==t+j*radar.HOUR for j,v in enumerate(q))
        hourly = [q[0][1],max(v[2] for v in q),min(v[3] for v in q),q[-1][4]]
        if list(r[1:5])!=hourly:
            if t+STEP>=daily.START:
                raise ValueError(f"H12 disagreement at {t}")
            diffs.append(dict(t=t,h12=r[1:5],hourly=hourly))
    return diffs


def clip(msg,cut):
    assert cut%43200==0 and msg["first"]<=cut<=msg["end"]
    out = dict(msg,end=cut)
    for k,step in (("days",43200),("four",14400),("btc",3600)):
        out[k] = [v for v in msg[k] if v["time"]+step<=cut]
        assert out[k][-1]["time"]+step==cut
    return out


def scan(exe,fw,s,first,btc):
    since = first[s]
    with fw.connect(o.RUNTIME,s) as db:
        left = db.execute("SELECT MIN(t) FROM candles WHERE period='12H'").fetchone()[0]
        assert left is not None and left%STEP==0
        complete = (max(left,since["1H"])+STEP-1)//STEP*STEP
        bars = fw._read(db,s,"12H",STEP,left,daily.END)
        hours = fw._read(db,s,"1H",radar.HOUR,complete,daily.END)
        four = fw._read(db,s,"4H",4*radar.HOUR,max(since["4H"],daily.capacity.warm_starts(daily.START)["4H"]),daily.END)
    pre = (complete-left)//STEP
    diffs = audit(bars[pre:],hours)
    start = max(daily.START,complete+STEP,(since["4H"]//STEP+1)*STEP)
    msg = dict(symbol=s,days=daily.old.candles(bars),four=daily.old.candles(four),btc=btc,
               first=start//1000,end=daily.END//1000)
    out = daily.old.invoke(exe,msg)
    cut = start+((daily.END-start)//STEP//2)*STEP
    check = daily.old.invoke(exe,clip(msg,cut//1000))
    assert out["clocks"]==2*((daily.END-start)//STEP+1)
    assert check["clocks"]==2*((cut-start)//STEP+1)
    for k in ("rows","trace"):
        assert check[k]==[r for r in out[k] if r["t"]<=cut]
    watches = [v for v in out["trace"] if "watch" in v]
    for v in watches:
        assert v["t"]%STEP==v["origin"]%STEP==0 and start<=v["t"]<=daily.END
        assert v["ready"]<v["broken"]<=v["origin"]+STEP<=v["t"] and v["extreme"]<v["lower"]
    print(s,len(watches),out["clocks"],flush=True)
    return dict(symbol=s,first=left,start=start,sha=out["sha"],clocks=out["clocks"],checked=len(bars)-pre,
                unchecked=pre,differences=diffs,clip=check["sha"],cut=cut,clocks_checked=check["clocks"],
                visible=watches,chart=[v for v in out["trace"] if "watch" not in v])


def main(root):
    out = root/"okx26-mac-twelve-watch.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(watch.SOURCE,watch.native.DIGEST)
    build,fw,paper = o.load_adapter()
    assert old["minimum_stop"]==paper.MIN_STOP_FRACTION and old["native"]["engines"]==radar.ENGINES
    assert old["sources"][daily.BRIDGE.name]==o.sha(daily.BRIDGE)
    assert daily.capacity.peers(fw,old["symbols"])==old["first"]
    with fw.connect(o.RUNTIME,"BTC-USDT-SWAP") as db:
        btc = daily.old.candles(fw._read(db,"BTC-USDT-SWAP","1H",radar.HOUR,
                                         daily.capacity.warm_starts(daily.START)["1H"],daily.END))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        bridge = folder/"main.swift"
        bridge.write_text(source())
        exe = radar.compile_native(build,folder,depth=True,bridge=bridge)
        assert old["native"]["generated"]==o.sha(folder/"Source.swift")
        with ThreadPoolExecutor(max_workers=3) as workers:
            packets = list(workers.map(lambda s:scan(exe,fw,s,old["first"],btc),old["symbols"]))
        data = dict(bridge=o.sha(bridge),inputs=[watch.native.DIGEST],windows=chain.WINDOWS,period="12H",
                    swift=subprocess.check_output(["swiftc","--version"],text=True),packets=packets,
                    engines=radar.ENGINES,symbols=old["symbols"])
    data["sources"] = {f.name:o.sha(f) for f in map(Path,[__file__,daily.__file__,watch.__file__,daily.BRIDGE,
                      radar.__file__,radar.BRIDGE,daily.old.__file__,daily.capacity.__file__,o.__file__,c.__file__])}
    with out.open("xb") as f:
        f.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

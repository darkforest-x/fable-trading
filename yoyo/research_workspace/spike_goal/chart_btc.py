"""Observe BTC as an instrument on the original all-days Mac chart schedule.

.venv/bin/python -m yoyo.research_workspace.spike_goal.chart_btc <directory>
Keep BTC as the unmodified benchmark. Verify the complete prior ETH stream
before removing it from the incremental output. No production Swift edits.
"""
from collections import Counter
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
from . import chart_monday as mon
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import depth
from . import funding as f
from . import leader_close as lc
from . import monday_reclaim as m
from . import observe as o
from . import peers as p
from . import radar
from . import recent as u
from . import reclaim as x

BTC, ETH = "BTC-USDT-SWAP","ETH-USDT-SWAP"


def both(body):
    marker = 'where sym != "BTC-USDT-SWAP"'
    assert body.count(marker)==1
    return body.replace(marker,'where sym == "BTC-USDT-SWAP" || sym == "ETH-USDT-SWAP"')


def source():
    # Reuse the Monday routing only, never the research BTC join transformation.
    body = both(lc.bridge())
    interval = "let interval = exhaustive ? 900.0 : 3600.0"
    assert body.count(interval)==1
    return body.replace(interval,"let interval = 900.0")


def validate(observed,prior,cut):
    expected = [{k:v for k,v in t.items() if k not in
                 ("entry","entry_time","levels","skip","week","expires")}
                for t in prior if t["symbol"]==ETH and t["t"]<=cut]
    assert expected==[t for t in observed if t["symbol"]==ETH]
    assert all(t["symbol"] in (BTC,ETH) and t["t"]<=cut for t in observed)
    assert not any(t["symbol"]==BTC and t["model"]=="M4-B" for t in observed)
    return len(expected)


def scan(exe,fw,symbols,b,short=False):
    at = b["prefix_check" if short else "cutoff"]
    raw,expires,n = radar.payload(fw,symbols,b,at)
    args = [exe]
    if b.get("monday"):
        raw = m.strip_prices(raw)
        args.append("--monday")
    if short:
        args.append("--exhaustive")
    assert expires==b["expires"] and n>=2 and not set(b["missing"]) & {BTC,ETH}
    assert hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    result = json.loads(subprocess.check_output(args,input=raw))
    start = b["start"]+(0 if b.get("monday") else p.DAY)
    assert result["decisions"] == 2*((at-start)//o.QUARTER)
    for t in result["rows"]:
        chart.check(t)
        assert start<t["t"] and not (b.get("monday") and t["arm"]=="V3")
    count = validate(result["rows"],b["rows"],at)
    return dict(rows=[t for t in result["rows"] if t["symbol"]==BTC],
                control=count,clocks=result["decisions"]//2,evaluated=result["evaluated"]//2)


def extract(old,build,fw,paper):
    assert old["symbols"][:2]==[BTC,ETH] and old["minimum_stop"]==paper.MIN_STOP_FRACTION
    assert {k:tuple(v) for k,v in old["windows"].items()}==x.WINDOWS
    unique = {b["feed_sha"]:b for b in old["batches"]}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        path = root/"main.swift"
        path.write_text(source())
        exe = radar.compile_native(build,root,depth=True,bridge=path)
        meta = dict(bridge=o.sha(path),generated=o.sha(root/"Source.swift"),engines=radar.ENGINES,
                    swift=subprocess.check_output(["swiftc","--version"],text=True))
        def job(b):
            result = scan(exe,fw,old["symbols"],b)
            if b.get("prefix_check"):
                check = scan(exe,fw,old["symbols"],b,True)
                assert check["rows"]==[r for r in result["rows"] if r["t"]<=b["prefix_check"]]
            return result
        with ThreadPoolExecutor(max_workers=3) as pool:
            index = {}
            for key,result in zip(unique,pool.map(job,unique.values())):
                index[key]=result
                if len(index)%20==0:
                    print(len(index),len(unique),flush=True)
    batches = []
    for b in old["batches"]:
        record = {k:v for k,v in b.items() if k not in ("rows","clocks","steps","decisions","evaluated")}
        batches.append(dict(record,**deepcopy(index[b["feed_sha"]])))
    radar.decisions(batches,fw,paper.MIN_STOP_FRACTION,x.WINDOWS)
    past = {k:r for k,r in depth.index(batches,"primary").items() if r["t"]>=u.START}
    now = {k:r for k,r in depth.index(batches,"recent").items() if r["t"]<u.SPLIT}
    stats = dict(inputs=len(index),clips=sum(bool(b.get("prefix_check")) for b in unique.values()),
                 shared=len(past),extended=mon.overlap(past,now),
                 **{k:sum(r[k] for r in index.values()) for k in ("control","clocks","evaluated")})
    print(stats,flush=True)
    for name in x.WINDOWS:
        rows = list(depth.index(batches,name).values())
        print(name,len(rows),Counter(t["arm"] for t in rows if "levels" in t),flush=True)
    return dict(batches=batches,native=meta,validation=stats,windows=x.WINDOWS,symbols=old["symbols"],
                first=old["first"],minimum_stop=paper.MIN_STOP_FRACTION,input=cm.FEED,increment=[BTC])


def costs():
    earlier = f.load_span(BTC,o.PERIODS["preceding"][0],u.SPLIT)
    rolling = u.history(BTC,earlier,f.get)
    assert [r for r in earlier["ticks"] if r[0]>=u.START]==[r for r in rolling["ticks"] if r[0]<=u.SPLIT]
    return dict(earlier=earlier,rolling=rolling)


def main(root):
    out = root/"okx26-chart-btc.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(costs)
        result = extract(old,*o.load_adapter())
        result["funding"] = future.result()
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

"""Replay the existing Mac two-hour preset at complete two-hour closes.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_two_hour <directory>
Pair UTC H1 bars in the registered warmup, discarding leading and trailing
incomplete pairs. Verify every overlapping 15m aggregation independently.
"""
from pathlib import Path
import hashlib
import json
import math
import subprocess
import sys

from . import capital as c
from . import chart_mac_half as mac
from . import chart_quarter as chart
from . import four_hour as h
from . import observe as o
from . import peers as p
from . import radar

STEP = 2*radar.HOUR


def source(template=h.source):
    text = template()
    for before,after in (
        ("// Standalone 4H chart","// Standalone 2H chart"),
        ("let h, q, f: [Candle]","let h, q, f, bars: [Candle]"),
        ("let h4 = closed(a.f, step, at)","let bars = closed(a.bars, step, at)"),
        ("step == 14400","step == 7200"),
        ("nativeH4Candles: h4","nativeH4Candles: closed(a.f, 14400, at)"),
    ):
        assert text.count(before)==1
        text = text.replace(before,after)
    text = text.replace(".h4",".h2").replace("h4","bars")
    assert "nativeH4Candles: closed(a.f, 14400, at)" in text
    return text


def aggregate(data,seconds):
    """Form only fully closed UTC two-hour bars with no missing smaller interval."""
    n = 7200//seconds
    assert seconds in (900,3600) and data
    at = data[0]["time"]
    assert at%seconds==0
    assert all(row["time"]==at+i*seconds and row["confirmed"] for i,row in enumerate(data))
    begin = int((-at%7200)//seconds)
    out = []
    for j in range(begin,len(data)-n+1,n):
        group = data[j:j+n]
        assert group[0]["time"]%7200==0 and group[-1]["time"]+seconds==group[0]["time"]+7200
        out.append(dict(group[0],high=max(r["high"] for r in group),low=min(r["low"] for r in group),
                        close=group[-1]["close"],volume=math.fsum(r["volume"] for r in group)))
    return out


def validate(a,cut):
    a["bars"] = aggregate(a["h"],3600)
    reference = aggregate(a["q"],900)
    assert a["bars"][-1]["time"]+7200==cut//STEP*7200
    by_stamp = {r["time"]:r for r in a["bars"]}
    for row in reference:
        other = by_stamp[row["time"]]
        assert all(row[k]==other[k] for k in ("open","high","low","close"))
        assert math.isclose(row["volume"],other["volume"],rel_tol=1.e-9,abs_tol=1.e-8)
    return len(reference)


def scan(exe,fw,symbols,b,short=False):
    at = b["prefix_check" if short else "cutoff"]
    raw,expires,n = radar.payload(fw,symbols,b,at)
    args = [exe]
    if b.get("monday"):
        raw = h.m.strip_prices(raw)
        args.append("--monday")
    assert expires==b["expires"] and hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    msg = json.loads(raw)
    checks = sum(validate(a,at) for a in msg["book"].values())
    encoded = json.dumps(msg,separators=(",",":"),allow_nan=False).encode()
    result = json.loads(subprocess.check_output(args,input=encoded))
    left = b["start"]+(0 if b.get("monday") else p.DAY)
    ticks = range((left//STEP+1)*STEP,at+1,STEP)
    assert result["decisions"]==n*len(ticks)
    for t in result["rows"]:
        chart.check(t)
        assert t["t"] in ticks and t["origin"]%STEP==0
        assert not (b.get("monday") and t["arm"]=="V3")
    return dict(result,two_sha=hashlib.sha256(encoded).hexdigest(),verified_pairs=checks)


def main(root):
    out = root/"okx26-mac-two-hour.json.gz"
    if out.exists():
        raise FileExistsError(out)
    assert o.sha(mac.TAB)==mac.TAB_SHA
    old = p.archive(h.cf.BASE/"okx26-chart-monday.json.gz",h.cm.FEED)
    data = h.extract(old,*o.load_adapter(),bridge_source=source,scan_fn=scan)
    counts = {b["two_sha"]:b["verified_pairs"] for b in data["batches"]}
    assert len(counts)==data["validation"]["inputs"]
    data.update(period="2H",generator=o.sha(Path(__file__)),driver=o.sha(Path(h.__file__)),
                chart_tab=mac.TAB_SHA,verified_pairs=sum(counts.values()))
    print("Compared 2H bars",data["verified_pairs"],flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

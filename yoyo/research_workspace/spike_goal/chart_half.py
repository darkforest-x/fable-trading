"""Run the existing 30m chart on the registered calendar without changing model settings.

.venv/bin/python -m yoyo.research_workspace.spike_goal.chart_half <directory>
Use only closed pairs of the historical 15m packet. The hourly mother, 4H lines,
BTC context and 15m retest series remain on their original clocks.
"""
from pathlib import Path
import hashlib
import json
import subprocess
import sys

from . import capital as c
from . import chart_cloud as cf
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import four_hour as h
from . import monday_reclaim as m
from . import observe as o
from . import peers as p
from . import radar

STEP = 2*o.QUARTER


def source():
    text = h.source()
    for old,new in (
        ("// Standalone 4H chart","// Standalone 30m chart"),
        ("let h, q, f: [Candle]","let h, q, f, bars: [Candle]"),
        ("CandlePeriod.h4.seconds","CandlePeriod.m30.seconds"),
        ("step == 14400","step == 1800"),
        ("rangePeriod(for: .h4) == .h4","rangePeriod(for: .m30) == .h1"),
        ("usesQuarterHourRetests(.h4)","usesQuarterHourRetests(.m30)"),
        ("let h4 = closed(a.f, step, at)","let bars = closed(a.bars, step, at)"),
        ("chartCandles: h4, chartPeriod: .h4, nativeH4Candles: h4",
         "chartCandles: bars, chartPeriod: .m30, nativeH4Candles: closed(a.f, 14400, at)"),
        ("chartPeriod: .h4, evalCandles: h4, evalPeriod: .h4",
         "chartPeriod: .m30, evalCandles: bars, evalPeriod: .m30"),
        ("compute(candles: h4, period: .h4","compute(candles: closed(a.h, 3600, at), period: .h1"),
        ("period: .h4, candles: h4, ranges: ranges","period: .m30, candles: bars, ranges: Array(ranges.suffix(1))"),
        ("rangePeriod: .h4","rangePeriod: .h1"),
    ):
        assert text.count(old)==1,old
        text = text.replace(old,new)
    return text.replace("h4.last!", "bars.last!")


def bars(q):
    """Two fully closed 15m bars at their UTC 30m open, ignoring an incomplete final pair."""
    first = q[0]["time"]
    assert first%1800==0
    assert all(v["time"]==first+i*900 and v["confirmed"] for i,v in enumerate(q))
    return [dict(a,high=max(a["high"],b["high"]),low=min(a["low"],b["low"]),
                 close=b["close"],volume=a["volume"]+b["volume"]) for a,b in zip(q[::2],q[1::2])]


def scan(exe,fw,symbols,b,short=False):
    at = b["prefix_check" if short else "cutoff"]
    raw,expires,n = radar.payload(fw,symbols,b,at)
    args = [exe]
    if b.get("monday"):
        raw = m.strip_prices(raw)
        args.append("--monday")
    assert expires==b["expires"] and hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    msg = json.loads(raw)
    for a in msg["book"].values():
        a["bars"] = bars(a["q"])
        assert a["bars"][-1]["time"]+1800==at//STEP*1800
    encoded = json.dumps(msg,separators=(",",":"),allow_nan=False).encode()
    result = json.loads(subprocess.check_output(args,input=encoded))
    left = b["start"]+(0 if b.get("monday") else p.DAY)
    ticks = range((left//STEP+1)*STEP,at+1,STEP)
    assert result["decisions"]==n*len(ticks)
    for t in result["rows"]:
        chart.check(t)
        assert t["t"] in ticks and t["origin"]%STEP==0
        assert not (b.get("monday") and t["arm"]=="V3")
    return dict(result,half_sha=hashlib.sha256(encoded).hexdigest())


def main(root):
    out = root/"okx26-chart-half.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED)
    data = h.extract(old,*o.load_adapter(),bridge_source=source,scan_fn=scan)
    data.update(period="m30",generator=o.sha(Path(__file__)),driver=o.sha(Path(h.__file__)))
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

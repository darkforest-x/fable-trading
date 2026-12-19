"""Freeze earlier calendar and raw coverage for the unchanged Mac daily payer rule.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_backward_inputs <directory>
Historical replication only. Read the existing OKX full-history store in place,
reuse registered funding archives first and fetch missing public months from the
same source. No credentials, simulated fills, model fitting or live positions.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

from . import capital as c
from . import early_rates as rates
from . import early_week as old
from . import mac_daily_structure as daily
from . import mac_half_follow as scope
from . import mac_preserve_watch as paid
from . import observe as o
from . import peers as p

START,END = o.millis("2024-06-01"),o.millis("2024-12-01")
WINDOWS = {"prior":(START,END)}
schedule = scope.scoped(rates.history.schedule,WINDOWS=WINDOWS)


def required(first,jobs):
    """Keep unavailable symbols out until the first NY week with complete warmup."""
    spans = {}
    for row in jobs:
        symbols = daily.capacity.available(first,row["start"])
        assert sorted(set(first)-set(symbols))==row["missing"]
        for s in symbols:
            spans.setdefault(s,row["start"])
    return {s:dict(first_week=week,left=max(START,p.ready(first[s]["5m"])),end=END)
            for s,week in spans.items()}


def prices(fw,s,first,span):
    """Validate exact desk warmups and weekly inputs and independently reaggregate D1."""
    h = daily.old.H
    bounds = daily.capacity.warm_starts(span["first_week"])
    left = span["left"]
    bounds["5m"] = min(bounds["5m"],left-289*o.FIVE)
    bounds["4H"] = min(bounds["4H"],max(first["4H"],daily.capacity.warm_starts(START)["4H"]))
    with fw.connect(o.RUNTIME,s) as db:
        first_day = db.execute("SELECT MIN(t) FROM candles WHERE period='1D'").fetchone()[0]
        assert first_day is not None and first_day%p.DAY==0
        complete = (max(first["1H"],first_day)+p.DAY-1)//p.DAY*p.DAY
        bounds["1H"] = min(complete,bounds["1H"])
        bounds["1D"] = first_day
        def bars(k,step):
            return fw._read(db,s,k,step,bounds[k],END)
        minutes = len(bars("5m",o.FIVE))
        four = len(bars("4H",4*h))
        hour = bars("1H",h)
        days = bars("1D",p.DAY)
    pre = (complete-first_day)//p.DAY
    offset = (complete-bounds["1H"])//h
    differences = daily.audit(days[pre:],hour[offset:],START)
    frame,digest = c.bars(s,left,END)
    assert int(frame.index[0].timestamp()*1000)==left-p.DAY and int(frame.index[-1].timestamp()*1000)==END
    return dict(bounds=bounds,counts={"5m":minutes,"4H":four,"1H":len(hour),"1D":len(days)},
                daily_unchecked=pre,prior_differences=differences,ohlc_sha256=digest)


def funding(root,spans,boundary):
    """Only exact instrument-month values. Keep ticks at the end to mark the last open leg."""
    jobs = [(root,s,q) for s in sorted(spans) for q in rates.months(spans[s]["left"],END)]
    sources,cache,by_symbol = {},[],{s:{} for s in spans}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for s,url,digest,rows,temp in pool.map(rates.fetch,jobs):
            assert url not in sources
            sources[url] = digest
            cache.append(temp)
            for t,r in rows:
                rates.f.merge(by_symbol[s],t,r)
            if len(sources)%30==0:
                print("funding",len(sources),len(jobs),flush=True)
    result = {}
    for s,span in spans.items():
        ticks = rates.checked(by_symbol[s],span["left"],END)
        assert ticks[-1]==boundary[s]["ticks"][0]
        result[s] = dict(ticks=ticks)
    return result,sources,cache


def main(root):
    out = root/"okx26-mac-backward-inputs.json.gz"
    if out.exists():
        raise FileExistsError(out)
    _,fw,paper = o.load_adapter()
    source = p.archive(old.EARLY/"okx26-early-history.json.gz",old.SOURCE)
    reference = p.archive(old.EARLY/"okx26-early-rates.json.gz",old.RATES)
    frozen = p.archive(paid.SOURCE,paid.SHA)
    assert min(a for a,b in frozen["windows"].values())==END
    assert frozen["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and frozen["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    assert source["minimum_stop"]==paper.MIN_STOP_FRACTION
    first = daily.capacity.peers(fw,source["symbols"])
    assert first==source["first"]
    jobs = list(schedule(fw,first))
    spans = required(first,jobs)
    print("packets",len(jobs),"members",len(spans),flush=True)
    bars = {s:prices(fw,s,first[s],v) for s,v in spans.items()}
    data,digests,caches = funding(root,spans,reference["funding"])
    sources = [__file__,old.__file__,rates.__file__,rates.f.__file__,rates.history.__file__,
               daily.__file__,daily.capacity.__file__,scope.__file__,o.__file__,p.__file__,c.__file__]
    result = dict(windows=WINDOWS,inputs=[old.SOURCE,old.RATES,paid.SHA],first=first,
                  symbols=source["symbols"],minimum_stop=paper.MIN_STOP_FRACTION,schedule=jobs,
                  spans=spans,bars=bars,funding=data,archives=digests,desk=o.DESK,
                  policy_sources=frozen["sources"],sources={f.name:o.sha(f) for f in map(Path,sources)},
                  **{k:frozen[k] for k in ("versions","costs","risk")})
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        if path.exists():
            path.unlink()
    print("verified",len(data),len(digests),sum(len(v["ticks"]) for v in data.values()))


if __name__=="__main__":
    main(Path(sys.argv[1]))

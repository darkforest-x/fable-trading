"""Verify realized OKX funding for the earlier fixed calendar and historical membership.

.venv/bin/python -m yoyo.research_workspace.spike_goal.early_rates <directory>
Read monthly OKX archives through the next local monthly file to cover UTC endpoints.
Never infer a missing funding print from a neighboring instrument.
"""
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

from . import capital as c
from . import early_history as history
from . import funding as f
from . import observe as o
from . import peers as p


def months(start,end):
    left,right = [datetime.fromtimestamp(t/1000,timezone.utc) for t in (start,end)]
    for i in range(left.year*12+left.month-1,right.year*12+right.month):
        yield f"{i//12:04}-{i%12+1:02}"


def spans(fw,first):
    out = {}
    for b in history.schedule(fw,first):
        start,end = history.WINDOWS[b["period"]]
        for s in sorted(set(first)-set(b["missing"])):
            left = max(start,p.ready(first[s]["5m"]))
            lo,hi = out.get(s,(left,end))
            out[s] = (min(lo,left),max(hi,end))
    return out


def parse(blob,name,symbol):
    with zipfile.ZipFile(io.BytesIO(blob)) as z,z.open(name[:-3]+"csv") as file:
        for row in csv.DictReader(io.TextIOWrapper(file)):
            if row["instrument_name"]!=symbol:
                raise ValueError("Incorrect archived instrument")
            yield int(row["funding_time"]),float(row["funding_rate"])


def checked(rates,start,end):
    rows = [[t,rates[t]] for t in sorted(rates) if start<=t<=end]
    assert rows and rows[0][0]==start and rows[-1][0]==end
    assert all(t%o.FIVE==0 for t,_ in rows)
    assert all(0<b[0]-a[0]<=f.EIGHT for a,b in zip(rows,rows[1:]))
    return rows


def fetch(task):
    root,s,month = task
    assert s.endswith("-USDT-SWAP") and s[:-10].isalnum()
    name = f"{s}-fundingrates-{month}.zip"
    path = f.BASE/s/name
    url = f"https://static.okx.com/cdn/okex/traderecords/swaprates/monthly/{month.replace('-','')}/{name}"
    cache = root/(".rates-"+name)
    if not path.exists() and not cache.exists():
        blob = f.get(url)
        assert list(parse(blob,name,s))
        with cache.open("xb") as stream:
            stream.write(blob)
    blob = (path if path.exists() else cache).read_bytes()
    return s,url,hashlib.sha256(blob).hexdigest(),list(parse(blob,name,s)),cache


def main(root):
    out = root/"okx26-early-rates.json.gz"
    if out.exists():
        raise FileExistsError(out)
    _,fw,_ = o.load_adapter()
    data = p.archive(p.REVIEWS,p.INPUTS["reviews"])
    needed = spans(fw,data["first"])
    jobs = [(root,s,m) for s,span in sorted(needed.items()) for m in months(*span)]
    rates = {s:{} for s in needed}
    sources,caches = {},[]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for s,url,sha,rows,path in pool.map(fetch,jobs):
            sources[url] = sha
            caches.append(path)
            for at,value in rows:
                f.merge(rates[s],at,value)
            if len(sources)%40==0:
                print(len(sources),len(jobs),flush=True)
    values = {s:dict(ticks=checked(rates[s],*span)) for s,span in needed.items()}
    print(len(sources),len(values),sum(len(b["ticks"]) for b in values.values()),flush=True)
    result = dict(input=p.INPUTS["reviews"],spans=needed,archives=sources,funding=values,
                  sources={v.name:o.sha(v) for v in map(Path,[__file__,f.__file__,history.__file__])})
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        if path.exists():
            path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))

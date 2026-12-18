"""Run the existing 15m V4.2 charts on their own confirmed structure boxes.

.venv/bin/python -m yoyo.research_workspace.spike_goal.local_quarter <directory>
Original reference and BTC-input hashes must agree at each source cutoff.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from . import capital as c
from . import chart_btc_capital as bc
from . import chart_capacity as mk
from . import chart_cloud as cf
from . import chart_demand as q
from . import chart_monday_capital as cm
from . import chart_quarter as chart
from . import local_five as local
from . import monday_reclaim as m
from . import observe as o
from . import peers as p
from . import radar


def count(batch,at,symbols):
    steps,part = divmod(at-batch["start"]-(0 if batch.get("monday") else p.DAY),o.QUARTER)
    assert steps>0 and part==0
    return steps*(symbols-len(batch["missing"]))


def combined(earlier,btc):
    packet = q.merge(earlier,btc)
    batches = []
    for b in packet["batches"]:
        assert b["decisions"]==count(b,b["cutoff"],len(packet["symbols"])-1)
        batches.append(dict(b,decisions=count(b,b["cutoff"],len(packet["symbols"]))))
    return dict(packet,batches=batches)


def scan(exe,fw,symbols,b,short=False):
    at = b["prefix_check" if short else "cutoff"]
    raw,expiry,n = radar.payload(fw,symbols,b,at)
    args = [exe]
    if b.get("monday"):
        raw = m.strip_prices(raw)
        args.append("--monday")
    if short:
        args.append("--exhaustive")
    assert expiry==b["expires"] and hashlib.sha256(raw).hexdigest()==b["clip_sha" if short else "feed_sha"]
    assert n==len(symbols)-len(b["missing"])
    result = json.loads(subprocess.check_output(args,input=raw))
    assert result["decisions"]==count(b,at,len(symbols)) and result["evaluated"]<=2*result["decisions"]
    for r in result["rows"]:
        chart.check(r)
        assert r["arm"] in chart.ARMS[1:] and r["origin"]%o.QUARTER==0
    return dict(result,until=at)


def main(root):
    out = root/"okx26-local-quarter.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = combined(p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED),
                   p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED))
    data = local.extract(old,[cm.FEED,bc.FEED],"m15",scan,*o.load_adapter())
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

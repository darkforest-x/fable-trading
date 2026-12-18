"""Apply the identical Demand review to the native quarter-hour chart ledger.

.venv/bin/python -m yoyo.research_workspace.spike_goal.chart_demand <directory>
Recombine only the registered BTC and ex-BTC packets with identical inputs.
"""
from pathlib import Path
import sys

from . import capital as c
from . import chart_btc as b
from . import chart_btc_capital as bc
from . import chart_capacity as mk
from . import chart_cloud as cf
from . import chart_monday_capital as cm
from . import four_demand as d
from . import peers as p


def source():
    marker = ' where sym == "BTC-USDT-SWAP" || sym == "ETH-USDT-SWAP"'
    body = b.source()
    assert body.count(marker)==1 and "let interval = 900.0" in body
    return body.replace(marker,"")


def merge(old,more):
    assert all(old[k]==more[k] for k in ("symbols","first","windows","minimum_stop"))
    assert len(old["batches"])==len(more["batches"])
    batches = []
    for a,y in zip(old["batches"],more["batches"]):
        assert all(a.get(k)==y.get(k) for k in ("feed_sha","period","week","start","cutoff","missing",
                                                "monday","expires","clip_sha","prefix_check"))
        assert all(r["symbol"]!=b.BTC for r in a["rows"]) and all(r["symbol"]==b.BTC for r in y["rows"])
        batches.append(dict(a,rows=a["rows"]+y["rows"]))
    return dict(old,batches=batches)


def main(root):
    out = root/"okx26-chart-demand.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = merge(p.archive(cf.BASE/"okx26-chart-monday.json.gz",cm.FEED),
                 p.archive(mk.BASE/"okx26-chart-btc.json.gz",bc.FEED))
    data = d.extract(feed,[cm.FEED,bc.FEED],source())
    with out.open("xb") as stream:
        stream.write(c.pack(data))


if __name__=="__main__":
    main(Path(sys.argv[1]))

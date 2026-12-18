"""Reconstruct native M15 fills before letting any M5 event suppress an origin.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.early_mac <directory>
Retain all valid original 15m charts to generate the control pool. Only the
M2-A stream is evaluated by early_mac_capital. Identical original contracts
reuse native receipts. Controls use the usual draw in the earlier windows.
"""
from collections import Counter
from pathlib import Path
import sys

from . import after_m1 as chain
from . import after_mid as mid
from . import capital as c
from . import early_single as s
from . import early_week_capital as prior
from . import local_boxes_capital as lb
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import reclaim_capital as rc

FOLDER = p.ROOT/"exp-spike-early-single-okx26-20261219-v1"
FEED = "f33d27dff598852df44705e31fdfb530f1e1011b3c0830a955bcd3ec44b0f836"
BEFORE = "4c0531e400a52910b241faa7acbb75c81592249236542c0d9c27525dd54790f2"


def check_quotes(batches,book,name):
    plans = {r["event"]:r for b in batches if b["period"]==name for r in b["rows"]}
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    assert len(plans)==sum(len(b["rows"]) for b in batches if b["period"]==name)
    assert actual.keys()==plans.keys()
    for k,t in actual.items():
        r = plans[k]
        assert r["entry_time"]==t["time"]==r["t"]+o.FIVE and r["entry"]==t["price"]
        assert (t["end_i"]-t["i"])*o.FIVE==r["expires"]-t["time"]
        assert all(t[q]==r[q] for q in ("score","model","side","symbol"))
        digits = 10 if t["symbol"]=="PEPE-USDT-SWAP" else 7
        assert [t["stop"],*t["targets"]]==[round(v*t["price"]/t["price"],digits) for v in r["levels"]]
    return dict(Counter(r["arm"] for r in plans.values()))


def main(root):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    out = root/"okx26-early-mac.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,standing,fees = prior.load()
    feed = p.archive(FOLDER/"okx26-early-single.json.gz",FEED)
    weekly = p.archive(chain.HIST/"okx26-early-week-capital.json.gz",mid.EARLY)
    assert s.SHA in feed["inputs"] and weekly["windows"]==feed["windows"]
    assert all(result[k]==weekly[k] for k in ("risk","costs","versions"))
    result["inputs"].extend([FEED,mid.EARLY])
    result["sources"].update({q.name:o.sha(q) for q in map(Path,[__file__,prior.__file__,s.__file__,
                              chain.__file__,mid.__file__,nt.__file__])})
    data,excluded = lb.executable(feed)
    result.update(excluded=excluded)
    engine = {k:result[k] for k in ("versions","risk","costs","inputs","seed")}
    engine.update(exec_sha={q.name:o.sha(q) for q in map(Path,[cap.__file__,c.__file__,rc.__file__,
                        chain.cc.__file__])},native=result["sources"]["nautilus_independent.py"])
    result["engine"] = engine
    caches = []
    for name in s.e.history.WINDOWS:
        reuse = rc.actuals(weekly["periods"][name],rc.actuals(standing[name]))
        book,used = cap.period(name,data,fees,root,engine,arms=(),windows=s.e.history.WINDOWS,
                               reuse=reuse,partial=True,tradables=data["symbols"],binary_btc=True)
        book["eligible"] = check_quotes(data["batches"],book,name)
        print(name,book["eligible"],len(book["tickets"]),len(book["reused"]),len(book["alternative"]),flush=True)
        result["periods"][name] = book
        caches.extend(used)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]))

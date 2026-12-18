"""Compare two and four hour Mac plans with identical eligibility and risks.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_two_hour_capital <directory> <signal SHA>
Reuse actual receipts only for identical economic terms. Draw the original
two matched controls on each window's 5m clock. Reproduce the H4 account.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import four_hour_capital as h
from . import four_warning as fw
from . import local_boxes_capital as lb
from . import mac_two_hour as signal
from . import observe as o
from . import peers as p

REF = p.ROOT/"exp-spike-four-warning-okx26-20261219-v1"/"okx26-four-warning.json.gz"
SHA = "35025be5a59b71de7f4f43f862ba4b4880bea3d4e0b8583b56d87901649535ec"


def check(book,rows):
    """Reconcile native closed-bar price level and delayed quotes, including micro-price symbols."""
    actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
    assert len(rows)==len(actual) and set(actual)=={r["event"] for r in rows}
    for r in rows:
        t = actual[r["event"]]
        assert r["model"]!="M2-D" and r["entry_time"]==t["time"]==r["t"]+o.FIVE
        assert all(r[key]==t[key] for key in ("symbol","model","side","score"))
        assert r["entry"]==t["price"] and t["end_i"]-t["i"]==(r["expires"]-r["entry_time"])//o.FIVE
        digits = 10 if t["symbol"]=="PEPE-USDT-SWAP" else 7
        assert [t["stop"],*t["targets"]]==[round(x*r["entry"]/r["entry"],digits) for x in r["levels"]]


def load(digest):
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,_,books,fees,rolling = chain.d.load()
    original = p.archive(fw.f.BASE/"okx26-four-hour-capital.json.gz",fw.fc.ORIGINAL)
    ref = p.archive(REF,SHA)
    assert original["engine"]["versions"]==result["versions"]==ref["versions"]
    assert all(original[k]==result[k]==ref[k] for k in ("costs","risk"))
    assert original["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
    result["inputs"].extend([fw.fc.ORIGINAL,SHA,digest])
    result.update(period="2H",windows=chain.x.WINDOWS,seed=20261219,
                  sources={v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,fw.__file__,h.__file__,
                           fw.fc.__file__,nt.__file__,c.__file__,lb.__file__,chain.d.__file__,chain.cap.__file__,
                           chain.rc.__file__,chain.cc.__file__,chain.mk.__file__,chain.fv.__file__])})
    return result,original,ref,books,fees,rolling


def main(root,digest):
    out = root/"okx26-mac-two-hour-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = p.archive(root/"okx26-mac-two-hour.json.gz",digest)
    result,original,ref,books,fees,rolling = load(digest)
    assert data["period"]==result["period"] and data["native"]["engines"]==signal.radar.ENGINES
    assert {k:tuple(v) for k,v in data["windows"].items()}==result["windows"]
    feed,result["excluded"] = lb.executable(data)
    engine = {k:v for k,v in result.items() if k!="periods"}
    caches = []
    for name in chain.x.WINDOWS:
        old = original["periods"][name]
        before = fw.identify(name,old,fees,rolling)
        assert before==ref["periods"][name]["four"]
        rates,shared,common = fees,None,set()
        if name=="recent":
            rates = rolling["funding"]
            shared,common = h.rolling_reuse(result["periods"]["primary"],feed,rolling,fees)
        reuse = chain.rc.actuals(old,chain.rc.actuals(books["4H"][name],
                                 chain.rc.actuals(books["15m"][name],shared)))
        book,used = chain.cap.period(name,feed,rates,root,engine,arms=h.chart.ARMS,reuse=reuse,
                         windows=chain.x.WINDOWS,partial=True,tradables=feed["symbols"],binary_btc=True)
        assert common<=set(book["reused"])
        caches.extend(used)
        rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]]
        check(book,rows)
        h.inspect(name,book,fees,rolling,before)
        for arm,accounts in book["accounts"].items():
            group = [t for t in book["tickets"] if t["event"].startswith(arm+"/")]
            book.setdefault("paired",{})[arm] = chain.study.paired_sample(dict(chain.cc.groups(group)))
            assert all(v["prior"]["end"]==before[arm][k]["end"] for k,v in accounts.items())
        result["periods"][name] = book
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in caches:
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

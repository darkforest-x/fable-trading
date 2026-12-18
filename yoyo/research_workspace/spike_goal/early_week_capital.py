"""Settle only the first eligible native V3 contract for each origin quarter.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.early_week_capital <directory> <feed SHA>
Reconcile the original selection prior to repricing earlier nonoverlapping
periods. Actual identical contracts reuse receipts, random clocks use the
original matcher on the eligible first-arrival ledger.
"""
from collections import Counter
from pathlib import Path
import sys

from . import capital as c
from . import early_history_capital as old
from . import early_week as signal
from . import local_boxes_capital as lb
from . import observe as o
from . import peers as p
from . import radar_capital as cap
from . import reclaim_capital as rc
from . import week_confirm as study
from . import week_first as first
from . import week_lower as lower


def plans(feeds,name):
    """Select by source time alone. The qualifying price is that clock's next closed quote."""
    rows,skipped = [],[]
    for j,batches in enumerate(feeds):
        raw = dict(batches=[dict(b,rows=[r for r in b["rows"] if r["arm"]=="V3"])
                            for b in batches if b["period"]==name])
        valid,removed = lb.executable(raw)
        rows.append([r for b in valid["batches"] for r in b["rows"]])
        skipped.extend(dict(source=j,**x) for x in removed)
    orders = [[dict(r,time=r["entry_time"],draw=0) for r in items] for items in rows]
    picks = first.select(*orders)
    index = [{r["event"]:r for r in items} for items in rows]
    selected = []
    for at,source,k in sorted(picks.values()):
        r = index[source][k]
        assert r["entry_time"]==at==r["t"]+o.FIVE and r["model"]!="M2-D"
        selected.append(dict(r,source=source))
    assert len({r["event"] for r in selected})==len(selected)
    return selected,skipped


def check_archive(result,books):
    feeds = lower.sources(result)
    summary = {}
    for name,ref in books.items():
        selected,removed = plans(feeds,name)
        assert {r["event"]:r["source"] for r in selected}==ref["picks"]
        summary[name] = dict(n=len(selected),excluded=removed)
    return summary


def load():
    result,_,_,earlier,_,_ = study.load()
    result["verified_first"] = check_archive(result,earlier)
    ledger = p.archive(signal.EARLY/"okx26-early-history-capital.json.gz",signal.LEDGER)
    assert all(result[k]==ledger[k] for k in ("risk","costs","versions"))
    assert signal.SOURCE in ledger["inputs"] and signal.RATES in ledger["inputs"]
    fees = p.archive(signal.EARLY/"okx26-early-rates.json.gz",signal.RATES)
    result["inputs"].extend([signal.LEDGER,signal.RATES,signal.SOURCE])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,old.__file__,
                              cap.__file__,rc.__file__,lb.__file__])})
    result.update(seed=20261219,windows=signal.history.WINDOWS)
    return result,ledger["periods"],fees["funding"]


def main(root,digest):
    out = root/"okx26-early-week-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,old_books,fees = load()
    feed = p.archive(root/"okx26-early-week.json.gz",digest)
    assert feed["inputs"]==[signal.SOURCE,first.SIGNALS]
    assert {k:tuple(v) for k,v in feed["windows"].items()}==result["windows"]
    result["inputs"].append(digest)
    engine = {k:v for k,v in result.items() if k!="periods"}
    # The interrupted pre-conversion run completed only non-BTC receipts.
    # Only reuse exact prior request hashes, including prices, rates and all orders.
    hashes = dict(engine["sources"])
    hashes["radar_capital.py"] = "c127288b2e6f14c7ca82ca1898a0b2cfd3f01d58a705092ae650eb8b8c3f1afc"
    hashes["early_week_capital.py"] = "79365e47ad4a55efc346ba8dd90c00ee98b710ba3a267e8aa7e7cfbdb9398b15"
    previous = dict(engine,sources=hashes)
    feeds = [[dict(b,rows=b[key]) for b in feed["batches"]] for key in signal.CLOCKS]
    caches = []
    for name in signal.history.WINDOWS:
        selected,excluded = plans(feeds,name)
        print(name,"first",len(selected),Counter(r["model"] for r in selected),flush=True)
        data = dict(feed,batches=[dict(period=name,rows=selected)])
        book,used = cap.period(name,data,fees,root,engine,arms=(),windows=signal.history.WINDOWS,
                               reuse=rc.actuals(old_books[name]),partial=True,tradables=data["symbols"],
                               binary_btc=True,previous_non_btc=previous)
        index = {r["event"]:r for r in selected}
        for t in book["tickets"]:
            r = index[t["event"]]
            if not t["draw"]:
                assert r["entry"]==t["price"] and r["entry_time"]==t["time"]
            assert all(t[k]==r[k] for k in ("model","symbol","score","side"))
        book.update(picks={k:r["source"] for k,r in index.items()},excluded=excluded)
        old.measure(name,book,fees)
        result["periods"][name] = book
        caches.extend(used)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

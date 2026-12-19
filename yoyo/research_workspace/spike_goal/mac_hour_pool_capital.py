"""Settle hourly plans against the H4-complete Mac account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_hour_pool_capital <directory> <feed SHA>
The recent ledger is partitioned. Neither the leaders nor their complement
alone represents a full H1 chart. Keep both with the original controls.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as half
from . import mac_four_structures_capital as four
from . import mac_goal_pace as pace
from . import mac_hour_pool as signal
from . import mac_smt_anchor as stats
from . import mac_two_hour_capital as quote
from . import observe as o
from . import peers as p

H4 = p.ROOT/"exp-spike-mac-four-structures-okx26-20261219-v1"/"okx26-mac-four-structures-capital.json.gz"
LEDGER = "8caf4dd64d6d8b23d1b92cb1003597c89f1790822e38c79d58cb9edd62222f5a"
PREFIX = "H1/"


def joined(*sources):
    book = dict(accounts={})
    for k in ("tickets","alternative"):
        group = [t for b in sources for t in b[k] if t["model"]!="M2-D"]
        assert len({(t["event"],t["draw"]) for t in group})==len(group)
        book[k] = group
    assert {(t["event"],t["draw"]) for t in book["alternative"]}<={
           (t["event"],t["draw"]) for t in book["tickets"]}
    return book


def reference(base,stream,ref,market,grid,prefix):
    differences = {}
    def verify(*args):
        differences.update(half.audit(*args))
    half.pool.verify_marks(stream,market,grid)
    book,meta = half.add.merge(base,stream,half.pool.eligible,prefix=prefix,verify=verify)
    assert all(ref[k]==v for k,v in meta.items()) and ref["btc_roundoff"]==differences
    chain.check_book(book,ref["accounts"],market,grid)
    return book,ref["accounts"],market,grid


def restore():
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    result,start = pace.load()
    x = signal.x
    full = p.archive(H4,LEDGER)
    old = p.archive(four.signal.LATE/"okx26-four-retest-capital.json.gz",chain.d.fr.LEDGER)
    current = p.archive(x.l.BASE/"okx26-quarter-capital.json.gz",x.l.LEDGER)
    selected = p.archive(x.wide.BASE/"okx26-recent-capital.json.gz",x.wide.ROLLING)
    rest = p.archive(chain.rc.WIDE,chain.rc.EXTRA)
    assert current["engine"]["inputs"][0]==x.qc.FEED and selected["engine"]["inputs"][0]==x.uc.FEED
    assert rest["engine"]["inputs"][:3]==[x.uc.FEED,x.l.LEDGER,x.wide.ROLLING]
    assert chain.d.fr.LEDGER in full["inputs"] and pace.SOURCE in full["inputs"]
    for d in (full,old,current,selected,rest):
        assert all(d[k]==result[k] for k in ("costs","risk")) and d["engine"]["versions"]==result["versions"]
        assert d["engine"]["sources"]["nautilus_independent.py"]==o.sha(Path(nt.__file__))
    recent = joined(selected["periods"]["recent"],rest["supplemental"])
    later = dict({k:joined(v) for k,v in current["periods"].items()},recent=recent)
    result["inputs"].extend([LEDGER,chain.d.fr.LEDGER,x.l.LEDGER,x.wide.ROLLING,chain.rc.EXTRA])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,signal.__file__,four.__file__,
            pace.__file__,stats.__file__,quote.__file__,quote.lb.__file__,half.__file__,half.add.__file__,
            chain.__file__,chain.cap.__file__,chain.cc.__file__,chain.rc.__file__,chain.fv.__file__,c.__file__,nt.__file__])})
    def open_h4(name):
        base,_,market,grid = start(name)
        stream = full["early"][name] if name in full["early"] else four.structural(old["periods"][name])
        return reference(base,stream,full["periods"][name],market,grid,four.PREFIX)
    return result,open_h4,later


def prepare(root,digest):
    result,start,late = restore()
    first = p.archive(root/"okx26-mac-hour-pool.json.gz",digest)
    early,middle,last = signal.inputs()
    assert first["inputs"]==signal.INPUTS and first["native"]==middle["sources"]
    assert {r["period"] for r in first["verified"]}==signal.x.WINDOWS.keys()
    assert [b["feed_sha"] for b in first["batches"]]==[b["feed_sha"] for b in early["batches"] if not b["monday"]]
    assert {k:tuple(v) for d in (first,middle,last) for k,v in d["windows"].items()}==chain.WINDOWS
    feed,removed = quote.lb.executable(dict(first,batches=first["batches"]+middle["batches"]+last["batches"]))
    prior = p.archive(pace.diag.SOURCE,pace.SOURCE)["early"]
    rates = p.archive(chain.early.EARLY/"okx26-early-rates.json.gz",chain.early.RATES)["funding"]
    result.update(early={},excluded=removed,seed=20261219,windows=chain.WINDOWS)
    result["inputs"].extend([digest,*signal.INPUTS,chain.early.RATES])
    result["engine"] = {k:result[k] for k in ("versions","risk","costs","seed","inputs","sources")}
    return result,start,feed,prior,late,rates


def main(root,digest):
    out = root/"okx26-mac-hour-pool-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,feed,early,late,rates = prepare(root,digest)
    caches = []
    for name in chain.WINDOWS:
        base,ref,market,grid = start(name)
        rows = [r for b in feed["batches"] if b["period"]==name for r in b["rows"]]
        if name in early:
            instruments = early[name]["instruments"]
            assert {r["symbol"] for r in rows}<=instruments.keys()
            reuse = chain.rc.actuals(dict(base,instruments=instruments))
            extra,used = chain.cap.period(name,feed,rates,root,result["engine"],arms=(),windows=chain.WINDOWS,
                                        reuse=reuse,partial=True,tradables=feed["symbols"][1:])
            caches.extend(used)
            result["early"][name] = extra
        else:
            extra = late[name]
        quote.check(extra,rows)
        data = half.measure(name,base,ref,extra,market,grid,prefix=PREFIX)
        added = {k[len(PREFIX):] for k in data["added"]}
        data["increment"] = stats.cell(extra["tickets"],added)
        data["source_count"] = len(rows)
        a = data["accounts"]["all"]
        result["periods"][name] = data
        print(name,len(rows),len(added),a["impact"]["added"],round(a["impact"]["net"],2),
              round(a["impact"]["delta"],2),flush=True)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for cache in caches:
        cache.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

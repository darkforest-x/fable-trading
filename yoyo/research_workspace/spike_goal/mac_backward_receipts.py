"""Reconstruct the earlier Mac candidate's exact execution books and controls.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_backward_receipts <directory> [context SHA]
Omitting the context digest prepares only reusable standing and weekly receipts.
Use original price-grid checks, clock-specific matching, native fills and
entry-time identity. Never choose a representative by its realized payout.
"""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import platform
import subprocess
import sys
from types import SimpleNamespace

from . import after_m1 as chain
from . import capital as c
from . import early_mac as fixed
from . import early_week_capital as weekly
from . import mac_add_half_capital as half
from . import mac_backward_context as context
from . import mac_five_pool_capital as five
from . import mac_four_structures_capital as four
from . import mac_hour_pool_capital as hour
from . import mac_union as union
from . import observe as o
from . import peers as p
from . import radar

NATIVE = context.native
BASE = NATIVE.base
NAME, = BASE.WINDOWS
SOURCE = p.ROOT/"exp-spike-mac-backward-context-okx26-20261219-v1"/"okx26-mac-backward-context.json.gz"
PREFIXES = {"two":half.add.PREFIX,"half":half.PREFIX,"four":four.PREFIX,"hour":hour.PREFIX,"five":five.PREFIX}


def primary(ledger):
    standing,removed = fixed.lb.executable(ledger)
    rows = [r for b in standing["batches"] for r in b["rows"] if NATIVE.h.candidate(r)]
    yield "standing",rows,removed
    streams = [[dict(b,rows=b[k]) for b in ledger["weekly"]["batches"]] for k in NATIVE.week.CLOCKS]
    rows,removed = weekly.plans(streams,NAME)
    yield "weekly",rows,removed


def four_rows(ledger):
    """Run only in the desk environment. Quote against its validated read-only store."""
    _,fw,_ = o.load_adapter()
    batches = [dict(b,rows=deepcopy(b["four"])) for b in ledger["batches"]]
    radar.decisions(batches,fw,ledger["minimum_stop"],BASE.WINDOWS)
    four.signal.verify(ledger["batches"],batches)
    return [dict(period=b["period"],rows=b["rows"]) for b in batches]


def desk_quotes():
    script = """from yoyo.research_workspace.spike_goal import mac_backward_receipts as m
ledger = m.p.archive(m.context.SOURCE,m.context.SHA)
m.sys.stdout.buffer.write(m.c.pack(m.four_rows(ledger)))"""
    payload = subprocess.check_output([".venv/bin/python","-c",script])
    return json.loads(gzip.decompress(payload))


def additional(ledger,extra):
    for name in ("fixed",*PREFIXES):
        if name=="four":
            packets = desk_quotes()
            assert len(packets)==len(ledger["batches"])
            batches = [dict(b,rows=packet["rows"]) for b,packet in zip(ledger["batches"],packets)]
            four.signal.verify(ledger["batches"],batches)
        else:
            batches = extra[name]["batches"]
        data,removed = fixed.lb.executable(dict(batches=batches))
        rows = [r for b in data["batches"] for r in b["rows"] if name!="four" or r["arm"] in four.signal.ARMS]
        yield name,rows,removed


def merge(books,kind,broad):
    """Priority is standing, first arrival, desktop M15, H2, M30, H4 structure, H1, M5."""
    if kind=="standing":
        return books[kind],{}
    if kind=="weekly":
        additions,aliases = union.prior.plan(books[kind])
        result,copies = chain.extend(broad,books[kind],additions)
        union.prior.verify_aliases(broad,books[kind],aliases,copies)
        return result,dict(copies=copies,aliases=aliases)
    if kind=="fixed":
        return union.merge(broad,books[kind])
    changes = {}
    def check(*args):
        changes.update(half.audit(*args))
    result,meta = half.add.merge(broad,books[kind],half.pool.eligible,prefix=PREFIXES[kind],verify=check)
    return result,dict(meta,btc_roundoff=changes)


def execute(root,engine,prior,books,broad,kind,rows):
    data = dict(first=prior["first"],symbols=prior["symbols"],batches=[dict(period=NAME,rows=rows)])
    assert all(r["symbol"] in prior["spans"] and r["model"]!="M2-D" for r in rows)
    reuse = None
    if kind in ("four","hour","five"):
        reuse = chain.rc.actuals(dict(broad,instruments=chain.instruments(*books.values())))
    else:
        donors = list(books.values())
        if kind=="half":
            donors.reverse()
        for donor in donors:
            reuse = chain.rc.actuals(donor,reuse)
    print("orders",kind,len(rows),flush=True)
    book,used = chain.cap.period(NAME,data,prior["funding"],root,engine,arms=(),windows=BASE.WINDOWS,
                      reuse=reuse,partial=True,tradables=data["symbols"][int(kind=="hour"):],
                      binary_btc=kind not in ("standing","hour"))
    for s,meta in book["instruments"].items():
        assert meta["start"]==prior["spans"][s]["left"] and meta["ohlc_sha256"]==prior["bars"][s]["ohlc_sha256"]
    book["eligible"] = fixed.check_quotes(data["batches"],book,NAME)
    if kind=="five":
        five.validate(rows,book)
    print("receipts",kind,book["eligible"],len(book["tickets"]),len(book.get("reused",[])),flush=True)
    return book,used


def inputs():
    from yoyo.layers.l3_backtest import nautilus_independent as nt
    import nautilus_trader
    import numpy as np
    import pandas as pd
    prior = p.archive(NATIVE.SOURCE,NATIVE.SHA)
    ledger = p.archive(context.SOURCE,context.SHA)
    assert NATIVE.SHA in ledger["inputs"]
    assert all(prior[k]==ledger[k] for k in ("versions","risk","costs","windows","first","symbols","minimum_stop"))
    assert prior["versions"]==[platform.python_version(),np.__version__,pd.__version__,nautilus_trader.__version__]
    assert prior["risk"]==[c.CAPITAL,c.SLOTS,c.RISK,c.CAP] and prior["costs"]==[c.MAKER,c.TAKER,c.SLIP]
    files = [__file__,context.__file__,NATIVE.__file__,BASE.__file__,fixed.__file__,weekly.__file__,fixed.lb.__file__,
             chain.__file__,chain.cap.__file__,chain.rc.__file__,chain.cc.__file__,c.__file__,nt.__file__,
             union.__file__,union.prior.__file__,half.__file__,half.add.__file__,half.pool.__file__,
             hour.__file__,five.__file__,four.__file__,four.signal.__file__,radar.__file__,chain.cp.__file__]
    sources = {f.name:o.sha(f) for f in map(Path,files)}
    for other in (prior["policy_sources"],ledger["sources"]):
        assert all(sources[k]==other[k] for k in sources.keys() & other.keys())
    engine = {k:prior[k] for k in ("versions","risk","costs","windows")}
    engine.update(seed=20261219,inputs=[NATIVE.SHA,context.SHA],sources=sources)
    return prior,ledger,engine


def main(root,digest=None):
    out = root/"okx26-mac-backward-receipts.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior,ledger,engine = inputs()
    caches,books,removed,audits = [],{},{},{}
    broad = None
    def settle(stream,config):
        nonlocal broad
        for kind,rows,excluded in stream:
            book,used = execute(root,config,prior,books,broad,kind,rows)
            books[kind] = book
            caches.extend(used)
            removed[kind] = excluded
            broad,audits[kind] = merge(books,kind,broad)
    # The initial native execution predates the desk-only H4 quote handoff.
    # Retain its exact request key, including each parent, price tape and rate vector.
    initial = dict(engine,sources={**engine["sources"],Path(__file__).name:
                   "dbfcd2fd614b96eb28bf0ff44f03ba2f7ec52c12216f57534092343cc1a69e54"})
    settle(primary(ledger),initial)
    if not digest:
        return
    extra = p.archive(SOURCE,digest)
    assert extra["inputs"][0]==context.SHA and extra["sources"]["mac_backward_context.py"]==engine["sources"]["mac_backward_context.py"]
    assert all(extra[k]==ledger[k] for k in ("symbols","first","windows","versions","risk","costs","minimum_stop"))
    full = dict(engine,inputs=engine["inputs"]+[digest])
    settle(additional(ledger,extra),full)
    meta = chain.instruments(*books.values())
    market_for = BASE.scope.scoped(chain.old.market_for,h=SimpleNamespace(WINDOWS=BASE.WINDOWS))
    market,grid = market_for(NAME,dict(instruments=meta),prior["funding"])
    half.pool.verify_marks(broad,market,grid)
    groups = dict(chain.cc.groups(broad["tickets"]))
    sample = chain.study.paired_sample(groups)
    assert not chain.cp.representatives(broad["tickets"])
    counts = {k:len(v) for k,v in groups.items()}
    print("pool",counts,flush=True)
    result = dict(full,initial_engine=initial,books=books,removed=removed,audits=audits,counts=counts,paired=sample)
    with out.open("xb") as stream:
        stream.write(c.pack(result))
    for path in set(caches):
        path.unlink()


if __name__=="__main__":
    main(Path(sys.argv[1]),*sys.argv[2:])

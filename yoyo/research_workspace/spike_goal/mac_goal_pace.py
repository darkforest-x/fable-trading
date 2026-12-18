"""Compare reference target room to the user's fixed six-month growth requirement.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_goal_pace <directory>
Only signal-close prices and scheduled weekly deadlines go to Swift. The estimate
assumes a hold until the natural NY expiry, both limits and no funding forecast.
This is an admission heuristic, not a bound or an execution model. Original
Nautilus receipts settle actual slippage, costs, funding and shorter holding times.
"""
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

from yoyo.monitor.monday_fib import week_window
from . import after_m1 as chain
from . import capital as c
from . import mac_add_half_capital as half
from . import mac_cloud_change as native
from . import mac_half_local as local
from . import mac_half_summer as diag
from . import mac_payoff as payoff
from . import observe as o
from . import peers as p
from . import radar

SOURCE = "47100c5f7294b6d7106277fee1f06838a7433353186280022f44a2cb42b13a07"
RULE = Path(__file__).with_name("radar")/"MacGoalPace.swift"


def build(tmp):
    main = tmp/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let values = try JSONDecoder().decode([MacGoalPace].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(values.map { $0.eligible }))
""")
    exe = tmp/"goal"
    subprocess.run(["swiftc","-O",str(RULE),str(main),"-o",str(exe)],check=True)
    return exe


def query(row,window):
    """Expose only the native plan at confirmation, immutable risk and calendar inputs."""
    return dict(model=row["model"],side=row["side"],close=row["close"],stop=row["stop"],
                mid=row["mid"],target=row["target"],signal=row["t"],expiry=week_window(row["t"])["expires"],
                delay=o.FIVE,window=window[1]-window[0],slots=c.SLOTS,risk=c.RISK,cap=c.CAP,
                taker=c.TAKER,maker=c.MAKER,slip=c.SLIP)


def projection(q):
    """Independently average the per-leg returns as fractions of the admission equity."""
    price,side = q["close"],q["side"]
    levels = radar.levels(q,price,0.)
    assert levels and 0<side*(price-q["stop"]) and side in (-1,1)
    size = min(q["cap"]/price,q["risk"]/abs(price-q["stop"]))
    legs = [size*(side*(x-price)-q["maker"]*x-(q["taker"]+q["slip"])*price) for x in levels[1:]]
    full = sum(legs)/2
    span = q["expiry"]-q["signal"]-q["delay"]
    assert 0<span<8*p.DAY
    required = math.pow(100.,span/q["slots"]/q["window"])-1
    return dict(full=full,required=required,keep=full>=required)


def load():
    result,restore,_,latest = half.load()
    ledger = p.archive(diag.SOURCE,SOURCE)
    assert all(ledger[k]==result[k] for k in ("versions","risk","costs"))
    assert {k:tuple(v) for k,v in ledger["windows"].items()}==chain.WINDOWS
    assert half.POOL in ledger["inputs"] and half.LEDGER in ledger["inputs"]
    result["inputs"].append(SOURCE)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,RULE,radar.__file__,native.__file__,
                       payoff.__file__,diag.__file__,local.__file__,half.pool.__file__])})
    books = {**ledger["early"],**latest}

    def opening(name):
        base,_,market,grid = restore(name)
        original = ledger["periods"][name]
        differences = {}
        def verify(*args):
            differences.update(half.audit(*args))
        book,meta = half.add.merge(base,books[name],half.pool.eligible,prefix=half.PREFIX,verify=verify)
        assert all(original[k]==v for k,v in meta.items()) and original["btc_roundoff"]==differences
        chain.check_book(book,original["accounts"],market,grid)
        return book,original["accounts"],market,grid
    return result,opening


def feeds(result):
    standing,chart,weekly,picks = payoff.archives(result)
    source = half.pool.signal
    two = p.archive(source.BASE/"okx26-mac-two-retest.json.gz",source.SOURCE)
    early = p.archive(half.summer.SOURCE.with_name("okx26-mac-two-pool.json.gz"),"4a1ed0e73c32c2533a1e8595a34a5ddd4473f7729f1ba2b7af3d8fb4da7f2f68")
    first,last = local.inputs()
    result["inputs"].extend([source.SOURCE,"4a1ed0e73c32c2533a1e8595a34a5ddd4473f7729f1ba2b7af3d8fb4da7f2f68",local.FEED,local.fixed.FEED])
    return [("",None,standing),(payoff.q.union.PREFIX,None,chart),
            (half.add.PREFIX,None,early["batches"]+two["batches"]),
            (half.PREFIX,None,first["batches"]+last["batches"]),
            *((chain.PREFIX,i,rows) for i,rows in enumerate(weekly))],picks


def rows(name,sources,wanted):
    """Resolve the archived first-arrival clock. A quote is checked only after selection."""
    groups,picks = sources
    selected = {}
    for prefix,j,blocks in groups:
        for b in blocks:
            if b["period"]!=name:
                continue
            for r in b["rows"]:
                if "levels" not in r:
                    continue
                k = prefix+r["event"]
                if k not in wanted or (j is not None and picks[name][r["event"]]!=j):
                    continue
                assert k not in selected
                selected[k] = r
    assert selected.keys()==wanted,(len(selected),len(wanted),sorted(wanted-selected.keys())[:3])
    return selected


def reconcile(name,actual,observed,grid,market):
    for k,t in actual.items():
        r = observed[k]
        assert all(r[key]==t[key] for key in ("model","side","score","symbol"))
        assert r["t"]==grid[t["i"]-1] and r["close"]==market[t["symbol"]][0][t["i"]-1]
        assert r["entry_time"]==t["time"]==r["t"]+o.FIVE and r["entry"]==t["price"]
        assert min(week_window(r["t"])["expires"],chain.WINDOWS[name][1])==r["expires"]==grid[t["end_i"]]
        digits = 10 if t["symbol"]=="PEPE-USDT-SWAP" else 7
        assert r["levels"]==radar.levels(r,r["entry"],0.)
        assert [t["stop"],*t["targets"]]==[round(v*t["price"]/t["price"],digits) for v in r["levels"]]


def main(root):
    out = root/"okx26-mac-goal-pace.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,opening = load()
    sources = feeds(result)
    with tempfile.TemporaryDirectory() as folder:
        exe = build(Path(folder))
        for name,window in chain.WINDOWS.items():
            book,prior,market,grid = opening(name)
            actual = {t["event"]:t for t in book["tickets"] if not t["draw"]}
            observed = rows(name,sources,actual.keys())
            queries = [query(observed[k],window) for k in actual]
            keep = native.invoke(exe,queries)
            projected = {k:projection(q) for k,q in zip(actual,queries)}
            assert keep==[r["keep"] for r in projected.values()]
            reconcile(name,actual,observed,grid,market)
            ids = {k for k,flag in zip(actual,keep) if flag}
            info = payoff.q.audit(name,book,prior,market,grid,ids)
            result["periods"][name] = dict(info,projection=projected,
                                   models=dict(Counter(actual[k]["model"] for k in ids)))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

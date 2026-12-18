"""Test a V4.2 lower 1.618 sweep followed by V3 weekly M2-A on the Mac 30m chart.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_half_echo <directory>
The earlier snapshot consumes no capital. Only the M30 pair's source differs
from the M15 comparison account. Chart crossings are post-execution labels.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import early_mac_capital as mac
from . import mac_add_half_capital as half
from . import mac_add_two as add
from . import mac_goal_pace as pace
from . import mac_half_local as data
from . import mac_half_summer as diag
from . import mac_union as union
from . import mac_m2_echo as standard
from . import observe as o
from . import peers as p


def times(info,rows):
    for k,record in info.items():
        assert record["clock"]=="30m"
        assert record["decision"]%data.mac.half.STEP==0 and record["earlier"]<=record["decision"]
        assert (record["earlier"]-o.FIVE)%data.mac.half.STEP==0
        assert record["decision"]+o.FIVE==rows[k]["time"]
        assert record["box"]["ready"]<=record["decision"]


def load():
    result,opening,_ = mac.load(union.ROOT,union.SHA)
    earlier = p.archive(union.ROOT/"okx26-early-mac-capital.json.gz",union.LEDGER)
    later = p.archive(mac.PRIOR,mac.MAC)
    receipts = p.archive(diag.SOURCE,pace.SOURCE)
    current = p.archive(data.fixed.BASE/"okx26-chart-mac-half-capital.json.gz",half.LEDGER)
    first,last = data.inputs()
    assert data.FEED in receipts["inputs"] and data.fixed.FEED in current["engine"]["inputs"]
    for item in (earlier,later,receipts,current):
        assert all(item[k]==result[k] for k in ("risk","costs"))
        assert (item if "versions" in item else item["engine"])["versions"]==result["versions"]
    refs = {**earlier["periods"],**later["periods"]}
    books = {**receipts["early"],**current["periods"]}
    assert refs.keys()==books.keys()==chain.WINDOWS.keys()
    result["inputs"].extend([union.LEDGER,mac.MAC,pace.SOURCE,half.LEDGER,data.FEED,data.fixed.FEED])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,mac.__file__,union.__file__,
                    add.__file__,data.__file__,mac.old.__file__,mac.fast.__file__,mac.fast.inside.__file__,
                    mac.fast.echo.__file__,chain.__file__,standard.__file__,chain.cap.__file__])})

    def start(name):
        inputs = opening(name)
        prior = refs[name]
        base,market,grid,_ = add.start(inputs,prior)
        ledger = books[name]
        half.pool.verify_marks(ledger,market,grid)
        feed = first if name in earlier["periods"] else last
        return inputs[0],inputs[2],base,prior,market,grid,feed,ledger
    return result,start


def evaluate(name,inputs):
    raw,left,_,prior,market,grid,feed,ledger = inputs
    weekly = standard.weekly(ledger)
    watch,excluded = mac.old.watch(feed,name,grid)
    actual = {t["event"]:t for t in ledger["tickets"] if not t["draw"]}
    for t in watch["tickets"]:
        r = actual[t["event"]]
        assert all(r[k]==v for k,v in t.items()) and r["model"]=="M1-C"
    parents,aliases = mac.old.cohort(watch,weekly)
    info = mac.fast.references(name,[feed["batches"]],dict.fromkeys(parents,0),watch,weekly,parents,clocks=("30m",))
    times(info,actual)
    record = chain.evaluate(name,raw,weekly,left,market,grid,parents)
    stats = mac.fast.details(record,mac.pc.subset(weekly,set(parents)),info,market,grid)
    record.update(reference=info,observed=sorted(t["event"] for t in watch["tickets"]),aliases=aliases,
                  excluded=excluded,details=stats,prior_observed=len(prior["observed"]),prior_parents=len(prior["parents"]))
    for label,v in record["accounts"].items():
        old = prior["accounts"][label]
        v.update(m15_end=old["end"],m15_dd=old["max_dd"],m15_delta=v["end"]-old["end"])
    print(name,len(watch["tickets"]),len(parents),stats["all"]["funded"]["n"],
          stats["all"]["signals"]["paid_final"],flush=True)
    return record


def main(root):
    out = root/"okx26-mac-half-echo.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start = load()
    for name in chain.WINDOWS:
        result["periods"][name] = evaluate(name,start(name))
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

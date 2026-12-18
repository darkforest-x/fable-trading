"""Diagnose the tightest prior half using signed 5m receipt paths, with hindsight.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_two_summer <directory> <pool SHA>
No order membership, fitted score, retrospective labels or winners are exported.
"""
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_two_pool_capital as pool
from . import observe as o
from . import peers as p
from . import week_frontier as week

SOURCE = p.ROOT/"exp-spike-mac-two-pool-okx26-20261219-v1"/"okx26-mac-two-pool-capital.json.gz"
PERIOD = "summer"


def summary(account):
    assert not account["skips"] and account["trades"]==len(account["accepted"])
    return {k:account[k] for k in ("trades","win","end","highest","max_dd","components","stress")}


def check(items,alt,ref,market,grid,actual):
    assert len(items)==ref["candidates"]==ref["bound"]["n"]
    measured = week.oracle.verify(items,market,grid,alt,ref["bound"])
    assert measured["peak"]>=ref["highest"]-1.e-5 and measured["end"]>=ref["end"]-1.e-5
    row = dict(candidates=len(items),original=ref["end"],drawdown=ref["max_dd"],original_peak=ref["highest"],
               relaxed=ref["bound"]["peak"],peak=measured["peak"],end=measured["end"],
               peak_path=summary(measured["witness"]),terminal_path=summary(measured["terminal_witness"]))
    if actual:
        row["weekly"] = week.weekly(items,market,grid,measured)
    return row


def main(root,digest):
    out = root/"okx26-mac-two-summer.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = p.archive(SOURCE,digest)
    result,opening = pool.q.load()
    assert all(result[k]==data[k] for k in ("versions","risk","costs"))
    assert pool.q.DIGEST in data["inputs"] and data["windows"][PERIOD]==[o.millis("2025-06-01"),o.millis("2025-12-01")]
    result.update(hindsight_only=True,windows={PERIOD:data["windows"][PERIOD]})
    result["inputs"].append(digest)
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,pool.__file__,pool.add.__file__,
                       week.__file__,week.oracle.__file__,c.__file__,chain.fv.__file__])})
    base,prior,market,grid = opening(PERIOD)
    assert prior["all"]["bound"]["peak"]<100000
    extra = data["early"][PERIOD]
    pool.verify_marks(extra,market,grid)
    book,meta = pool.add.merge(base,extra,pool.eligible)
    ref = data["periods"][PERIOD]
    assert all(ref[k]==v for k,v in meta.items())
    chain.check_book(book,ref["accounts"],market,grid)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    groups = dict(chain.cc.groups(book["tickets"]))
    for label in ("random1","random2"):
        assert {t["event"] for t in groups[label]}=={t["event"] for t in groups["matched"]}
    results = {}
    for label,items in groups.items():
        row = check(items,alt,ref["accounts"][label],market,grid,label in ("all","matched"))
        print(label,len(items),round(row["relaxed"],2),round(row["peak"],2),round(row["end"],2),
              row["terminal_path"]["trades"],row.get("weekly",{}).get("minimum_profitable_prior_weeks"),flush=True)
        results[label] = row
    result["periods"][PERIOD] = results
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]),sys.argv[2])

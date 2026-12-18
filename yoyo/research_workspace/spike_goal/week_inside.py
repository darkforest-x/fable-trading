"""Require the first eligible tagged V3 M1-C close to reclaim Monday low.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.week_inside <directory>
The finished Monday levels are rebuilt from precisely one NY day. A later
quote cannot rescue an earlier close below the range.
"""
from functools import lru_cache
import hashlib
from pathlib import Path
import sys

from . import capital as c
from . import observe as o
from . import peers as p
from . import reclaim as x
from . import week_confirm as study
from . import week_lower as lower

REF = p.ROOT/"exp-spike-week-lower-okx26-20261219-v1"/"okx26-week-lower.json.gz"
SHA = "c7ce05ea57819dbdc0f5696f99c25506f5efed459cbbeb2c67b86db67bf5b5fc"


def monday(rows,start):
    assert len(rows)==288 and all(r[0]==start+j*o.FIVE for j,r in enumerate(rows))
    high,low = max(r[2] for r in rows),min(r[3] for r in rows)
    assert high>low>0
    return dict(start=start,ready=start+p.DAY,high=high,low=low,mid=(high+low)/2,
                digest=hashlib.sha256(c.pack(rows)).hexdigest())


@lru_cache(None)
def levels(symbol,start):
    frame,_ = c.bars(symbol,start,start+p.DAY)
    # The capital archive is indexed by close, the Mac input by bar open.
    rows = [(int(stamp.value//1000000)-o.FIVE,*values)
            for stamp,*values in frame.tail(288).itertuples(name=None)]
    return monday(rows,start)


def decide(row,box):
    """Use the signal close, never the admission or an intrabar high."""
    assert row["t"]>=box["ready"] and row["mid"]==box["mid"] and row["target"]==box["high"]
    assert row["swept"] and row["side"]==1 and row["model"]=="M1-C"
    return dict(box,signal=row["t"],price=row["close"],inside=row["close"]>box["low"])


def main(root):
    out = root/"okx26-week-inside.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,base,direct,earlier,fees,rolling = study.load()
    feeds = lower.sources(result)
    ref = p.archive(REF,SHA)
    assert ref["inputs"]==result["inputs"]
    assert all(ref[k]==result[k] for k in ("versions","costs","risk"))
    result["inputs"].append(SHA)
    result["sources"][Path(__file__).name] = o.sha(Path(__file__))
    for name in x.WINDOWS:
        book,market,grid,rows,tags = lower.opening(name,base,direct,earlier,fees,rolling,feeds)
        prior = ref["periods"][name]
        assert sorted(tags)==prior["tags"]
        assert lower.evaluate(name,book,prior["base"],market,grid,tags)==prior["lower"]
        dates = {}
        for batches in feeds:
            for b in batches:
                if b["period"]==name:
                    assert dates.setdefault(b["week"],b["start"])==b["start"]
        checks = {k:decide(r,levels(r["symbol"],dates[r["week"]])) for k,r in tags.items()}
        keep = {k:r for k,r in tags.items() if checks[k]["inside"]}
        inside = lower.evaluate(name,book,prior["lower"],market,grid,keep)
        result["periods"][name] = dict(checks=checks,inside=inside)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

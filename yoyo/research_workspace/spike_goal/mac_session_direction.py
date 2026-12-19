"""Offline stress bound for a universal Mac direction chosen three times per NY day.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_session_direction <directory>
No selection paths are saved. Existing contracts cross sessions without a reset.
"""
from datetime import datetime
from pathlib import Path
import sys

from . import after_m1 as chain
from . import capital as c
from . import mac_day_direction as daily
from . import observe as o
from . import peers as p

SOURCE = p.ROOT/"exp-spike-mac-day-direction-okx26-20261219-v1"/"okx26-mac-day-direction.json.gz"
DIGEST = "ade197ee5352a848ba85bdfff766f12df7060f214a71771233f2bd358660ecbc"
base = daily.base


def session(quote):
    """Bucket the completed signal in NY civil time, even on 23 or 25 hour Sundays."""
    t = datetime.fromtimestamp((quote-o.FIVE)/1000,base.ny.ZONE)
    date = t.date().isoformat()
    assert date==base.date_of(quote)
    return date,t.hour//8


def load():
    result,start,_ = base.load()
    old = p.archive(SOURCE,DIGEST)
    assert old["hindsight_only"] and old["sources"][Path(daily.__file__).name]==o.sha(Path(daily.__file__))
    assert old["sources"][Path(base.__file__).name]==o.sha(Path(base.__file__))
    assert result["inputs"]+[daily.DIGEST]==old["inputs"]
    assert all(result[k]==old[k] for k in ("costs","risk","versions"))
    result.update(windows=chain.WINDOWS)
    result["inputs"].extend([daily.DIGEST,DIGEST])
    result["sources"].update({v.name:o.sha(v) for v in map(Path,[__file__,daily.__file__,base.__file__,
                             base.ny.__file__,chain.__file__,o.__file__,c.__file__])})
    return result,start,old


def main(root):
    out = root/"okx26-mac-session-direction.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,old = load()
    for name in chain.WINDOWS:
        book,ref,market,grid = start(name)
        record = {}
        for label,items in chain.cc.groups(book["tickets"]):
            paths = [base.hull.signed(t,market,grid) for t in items]
            sizes = [base.priority.exposure(t,market) for t in items]
            assert all(grid[t["i"]]==t["time"] for t in items)
            blocks = {t["i"]:session(t["time"]) for t in items}
            row = daily.solve(items,paths,sizes,blocks)
            prior = old["periods"][name][label]
            assert len({d for d,_ in blocks.values()})==prior["days"]
            assert row["days"]==len(set(blocks.values())) and row["clocks"]==prior["clocks"]
            assert all(row[k]>=prior[k]-1.e-5 for k in ("peak","end"))
            assert all(ref[label][k]==v for k,v in prior["prior"]["mandatory"]["original"].items())
            row.update(sessions=row.pop("days"),two_sided_sessions=row.pop("two_sided_dates"))
            record[label] = dict(row,prior=prior)
            print(name,label,row["sessions"],round(row["peak"],2),round(row["end"],2),
                  row["boundary_width"],row["relaxations"],flush=True)
        result["periods"][name] = record
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

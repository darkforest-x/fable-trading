"""Inspect the complete native ranked list at each Mac radar clock.

.venv/bin/python -m yoyo.research_workspace.spike_goal.depth <directory>
Only live candidates with an actual radar object at the cutoff enter either pool.
"""
import sys
from collections import Counter
from pathlib import Path

from . import capital as c
from . import confirmation_capital as cc
from . import concurrency as co
from . import observe as o
from . import peers as p
from . import radar
from . import radar_protected as rp
from . import trap
from . import trap_capital as tc

FIELDS = {"rank", "winner", "winner_stage", "winner_plan"}


def index(batches, name):
    items = [t for b in batches if b["period"] == name for t in b["rows"]
             if t.get("skip") not in ("outside_period", "repeat")]
    result = {t["event"]: t for t in items}
    assert len(items) == len(result)
    return result


def reconcile(old, new):
    """Match first clocks by original identity. An earlier rejected review still consumes the event."""
    assert old.keys() <= new.keys()
    summary = {}
    for event, row in new.items():
        head = old.get(event)
        if row["rank"] == 1:
            assert {k: v for k, v in row.items() if k not in FIELDS} == head
        else:
            assert head is None or row["t"] < head["t"]
        change = "same"
        if head is None:
            change = "hidden"
        elif head["t"] != row["t"]:
            change = "earlier"
        summary[event] = dict(change=change, prior_t=head and head["t"],
                              before=bool(head and "levels" in head), after="levels" in row)
    return summary


def verify(data, original, warnings):
    winners = []
    for b in data["batches"]:
        full = b.pop("expanded")
        winners.append(dict(b))
        b["rows"] = full
    trap.verify(original, dict(batches=winners))
    assert [dict(b, rows=[r for r in b["rows"] if r["model"] == "M2-D"]) for b in winners] == warnings["batches"]
    return winners


def main(root):
    out = root / "okx26-depth.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(rp.BOTH.parent / "okx26-confirmation.json.gz", cc.FEED)
    warnings = p.archive(co.TRAPS.parent / "okx26-radar-trap.json.gz", tc.FEED)
    data = radar.run(compare=True, traps=True, depth=True)
    winners = verify(data, old, warnings)
    _, fw, paper = o.load_adapter()
    radar.decisions(data["batches"], fw, paper.MIN_STOP_FRACTION)
    data.update(inputs=[cc.FEED, tc.FEED], changes={})
    for name in o.PERIODS:
        new = index(data["batches"], name)
        changes = reconcile(index(winners, name), new)
        data["changes"][name] = changes
        print(name, Counter((d["change"], d["before"], d["after"]) for d in changes.values()))
        print(name, Counter((new[k]["arm"], new[k]["model"]) for k, d in changes.items()
                            if d["after"] and d["change"] != "same"))
    payload = c.pack(data)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

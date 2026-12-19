"""Test the one remaining 1.618 window whose optimistic bound did not exclude 100x.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_extension_limit <directory>
Hindsight diagnostic. No individual membership, event identifiers or decisions
are released. Original native receipts, account limits and fees are unchanged.
"""
from math import prod
from pathlib import Path
import sys
import tempfile

from . import after_m1 as chain
from . import capital as c
from . import mac_extension_middle as prior
from . import mac_half_runway as run
from . import observe as o
from . import peers as p


def requirements(weeks,terminal):
    """Bound final wealth given a limit on the number of profitable flat-to-flat weeks."""
    factors = sorted((r["end"]/c.CAPITAL for r in weeks),reverse=True)
    assert all(r>=1 for r in factors)
    curve = [c.CAPITAL*prod(factors[:k]) for k in range(len(weeks)+1)]
    assert abs(curve[-1]-terminal)<run.EPS
    assert all(abs(v-run.TARGET)>run.EPS for v in curve)
    required = next((k for k,v in enumerate(curve) if v>run.TARGET),None)
    return dict(minimum=required,ceilings=curve,relative_slack=1-run.TARGET/terminal)


def recent(inputs,record):
    whole,_,market,grid = inputs
    ids = {k for k,v in record["proof"].items() if v["keep"]}
    book = prior.side.peer.q.pc.subset(whole,ids)
    chain.check_book(book,record["accounts"],market,grid)
    alt = {chain.cap.key(t):t for t in book["alternative"]}
    data = {}
    groups = dict(chain.cc.groups(book["tickets"]))
    for label,items in groups.items():
        actual = label in ("all","matched")
        if not actual:
            assert {t["event"] for t in items}=={t["event"] for t in groups["matched"]}
        ref = record["accounts"][label]
        row = run.earlier.old.check(items,alt,ref,market,grid,actual)
        if actual:
            rows = row["weekly"]["weeks"]
            row["profitable"] = requirements(rows,row["end"])
            row["sensitivity"] = run.earlier.sensitivity(rows)
            row["runway"] = run.prefixes(items,market,grid,ref,row)
        print(label,len(items),row["original"],row["peak"],row["end"],
              row["terminal_path"]["trades"],row["terminal_path"]["win"],row.get("sensitivity"),flush=True)
        data[label] = row
    return data


def main(root):
    out = root/"okx26-mac-extension-limit.json.gz"
    if out.exists():
        raise FileExistsError(out)
    result,start,lo,hi = prior.side.load()
    old = p.archive(prior.FILE,prior.SHA)
    assert all(old[k]==result[k] for k in ("inputs","risk","costs","versions"))
    assert old["sources"]["mac_last_extension.py"]==o.sha(Path(prior.side.__file__))
    assert {k:tuple(v) for k,v in old["windows"].items()}==chain.WINDOWS
    bounds = {k:{label:a["bound"]["peak"] for label,a in v["accounts"].items()} for k,v in old["periods"].items()}
    assert [k for k,v in bounds.items() if v["all"]>run.TARGET]==["recent"]
    result["inputs"].append(prior.SHA)
    result.update(windows=chain.WINDOWS,hindsight_only=True,relaxed=bounds,target=run.TARGET)
    solver = run.earlier.old
    result["sources"].update({f.name:o.sha(f) for f in map(Path,[__file__,prior.__file__,prior.side.__file__,
        prior.side.RULE,run.__file__,run.earlier.__file__,solver.__file__,solver.week.__file__,
        solver.week.oracle.__file__,chain.__file__,chain.fv.__file__,chain.cc.__file__,c.__file__])})
    name = "recent"
    inputs = start(name)
    ref = old["periods"][name]
    with tempfile.TemporaryDirectory() as folder:
        rows = prior.side.messages(inputs[0]["tickets"],inputs[-1],lo[name]["observed"],hi[name]["observed"])
        assert prior.side.verify(rows,prior.side.build(Path(folder)))==ref["proof"]
    result["periods"][name] = recent(inputs,ref)
    with out.open("xb") as stream:
        stream.write(c.pack(result))


if __name__=="__main__":
    main(Path(sys.argv[1]))

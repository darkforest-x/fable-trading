"""Decompose observed per-plan net R changes without changing orders, risk, or clocks.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_mix <directory>
Shared cells require the same contract, full subtype and direction. All weights
are historical labels for attribution only. No cell is used to admit a trade.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from math import fsum, isclose, isfinite
from pathlib import Path
import sys

from . import mac_v6_first_loss as loss

m = loss.m
LABELS = ("matched", "random1", "random2")
FIELDS = ("left", "right", "delta", "within", "mix", "exit", "enter")


def decompose(left, right):
    """Use each full sample as denominator, even for cells unique to one side."""
    def describe(block):
        if not block or any(not series or not all(map(isfinite, series)) for series in block.values()):
            raise ValueError("Expected nonempty cells of finite observations")
        total = sum(map(len, block.values()))
        return {k: (len(v)/total, fsum(v)/len(v)) for k, v in block.items()}

    a, b = describe(left), describe(right)
    shared = sorted(a.keys() & b.keys())
    x = fsum(p*r for p, r in a.values())
    y = fsum(p*r for p, r in b.values())
    parts = dict(
        within=fsum((a[k][0]+b[k][0])*(b[k][1]-a[k][1])/2 for k in shared),
        mix=fsum((a[k][1]+b[k][1])*(b[k][0]-a[k][0])/2 for k in shared),
        exit=-fsum(a[k][0]*a[k][1] for k in sorted(a.keys()-b.keys())),
        enter=fsum(b[k][0]*b[k][1] for k in sorted(b.keys()-a.keys())))
    assert isclose(fsum(parts.values()), y-x, abs_tol=1.e-12)
    return dict(left=x, right=y, delta=y-x, **parts)


def record(row):
    """Attach shifted net labels to the original ID, cell and UTC Monday week."""
    assert row["payer"] and row["side"] in (-1, 1) and row["signal"]+m.o.FIVE == row["matched"]["time"]
    day = datetime.fromtimestamp(row["signal"]/1000, timezone.utc).date()
    cell = "/".join((row["symbol"], row["model"], str(row["side"])))
    values = {}
    for label in LABELS:
        v = row[label]
        assert isclose(v["gross"]-v["fees"]-v["friction"]-v["funding"], v["net"], abs_tol=1.e-9)
        values[label] = v["net"]
    values["excess"] = values["matched"]-(values["random1"]+values["random2"])/2
    return dict(symbol=row["symbol"], week=(day-timedelta(days=day.weekday())).isoformat(),
                cell=cell, signal=row["signal"], values=values)


def compare(left, right):
    def group(rows, label):
        cells = defaultdict(list)
        for r in rows.values():
            cells[r["cell"]].append(r["values"][label])
        return cells

    result = {}
    for label in (*LABELS, "excess"):
        a, b = group(left, label), group(right, label)
        result[label] = decompose(a, b)
        for key, block in (("left", left), ("right", right)):
            assert isclose(result[label][key], fsum(r["values"][label] for r in block.values())/len(block),
                           abs_tol=1.e-12)
    for key in FIELDS:
        expected = result["matched"][key]-(result["random1"][key]+result["random2"][key])/2
        assert isclose(result["excess"][key], expected, abs_tol=1.e-12)
    shared = sorted(a.keys() & b.keys())
    result["coverage"] = dict(
        shared=len(shared), left_cells=len(a), right_cells=len(b),
        left=sum(len(a[k]) for k in shared), right=sum(len(b[k]) for k in shared),
        sparse=sum(min(len(a[k]), len(b[k])) == 1 for k in shared))
    return result


def sensitivity(left, right):
    """Remove every member of each source cluster, preserving both controls."""
    out = compare(left, right)
    for field in ("symbol", "week"):
        cases = out[field] = {}
        for value in sorted({r[field] for block in (left, right) for r in block.values()}):
            a, b = ({k: v for k, v in block.items() if v[field] != value} for block in (left, right))
            cases[value] = compare(a, b)
    return out


def period(account, paired, bounds):
    source = paired["rows"]
    eligible = {k: record(r) for k, r in source.items() if r["payer"]}
    assert len(eligible) == paired["eligible"] and len(source) == paired["paired"]
    assert all(bounds[0] <= r["signal"] < bounds[1] for r in eligible.values())
    for label in LABELS:
        total = fsum(r["values"][label] for r in eligible.values())
        assert isclose(total, paired["unit"][label]["net"], abs_tol=1.e-9)
    rows = account["rows"]
    for k, row in rows.items():
        loss.reconcile(row, source.get(k))
    assert len(rows) == account["trades"]
    assert isclose(1000+fsum(r["net"]*r["risk"] for r in rows.values()), account["end"], abs_tol=1.e-6)
    funded = {k: eligible[k] for k in rows if k in source}
    totals = {}
    for scope, group in (("eligible", eligible), ("funded", funded)):
        totals[scope] = {label: dict(n=len(group), wins=sum(source[k][label]["net"] > 0 for k in group),
                                    **{f: fsum(source[k][label][f] for k in group) for f in m.src.FIELDS})
                         for label in LABELS}
    return dict(eligible=eligible, funded=funded, missing=sorted(rows.keys()-source.keys()), totals=totals,
                original=paired["original"], paired=paired["paired"],
                account={k: account[k] for k in ("trades", "win", "components", "end", "max_dd")})


def main(root):
    target = root/"okx26-mac-v6-mix.json.gz"
    if target.exists():
        raise FileExistsError(target)
    original = m.p.archive(loss.SOURCE, loss.SHA)
    pairs = m.p.archive(loss.PAIRS, loss.DIGEST)
    keys = ("windows", "risk", "versions", "costs", "keys")
    assert all(original[k] == pairs[k] for k in keys)
    assert original["locked"] == "4/8@2x7" and tuple(loss.pairs.LABELS) == LABELS
    assert original["costs"] == [m.c.MAKER, m.c.TAKER, m.c.SLIP]
    for doc, module in ((original, loss.original), (pairs, loss.pairs)):
        for f in map(Path, (module.__file__, m.c.__file__)):
            assert doc["sources"][f.name] == m.o.sha(f)
    result = {k: original[k] for k in (*keys, "locked")}
    result.update(inputs=[loss.SHA, loss.DIGEST], periods={}, comparisons={},
                  sources={Path(f).name: m.o.sha(Path(f)) for f in
                           (__file__, loss.__file__, loss.original.__file__, loss.pairs.__file__, m.c.__file__)})
    for n in loss.original.history.NAMES:
        account = original["periods"][n]["all"][result["locked"]]
        view = period(account, pairs["periods"][n], result["windows"][n])
        result["periods"][n] = view
        if n != "prior":
            assert result["windows"]["prior"][1] <= result["windows"][n][0]
            prior = result["periods"]["prior"]
            assert not prior["eligible"].keys() & view["eligible"].keys()
            result["comparisons"][n] = {s: sensitivity(prior[s], view[s]) for s in ("eligible", "funded")}
        print(n, len(view["eligible"]), len(view["funded"]), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

"""Compare historical paired availability and causal support on fixed Mac receipts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_support_overlap <directory>
All four cells were measured previously. Never put a pairing flag into an
admission rule. Compare on common account keys and report non-nested masks.
"""
from math import isclose
from pathlib import Path
import sys

from . import mac_v6_support_drawdown as draw

grid = draw.panel
m, h, panel = grid.m, grid.h, grid.panel
support = grid.warm.past
coverage = support.coverage
release, edge = coverage.release, coverage.edge


def cells(records, proof):
    if records.keys() != proof.keys() or not records:
        raise ValueError("Candidate sets differ")
    pair = {k for k, r in records.items() if r["controls"]}
    keep = {k for k, r in proof.items() if r["keep"]}
    return dict(full=set(records), paired=pair, warm=keep, both=pair & keep)


def contrast(before, after):
    change = panel.difference(before, after)
    result = dict(change, equal_dd=sum(abs(before[k]["max_dd"]-row["max_dd"]) <= 1.e-9
                                       for k, row in after.items()))
    result["gates"] = coverage.transition(before, after)
    return result


def bridge(groups, books, ref):
    """Walk only subset edges, reversing the last comparison in the identity."""
    result = {}
    for a, b in (("full", "paired"), ("paired", "both"), ("warm", "both"), ("full", "warm")):
        assert groups[b] <= groups[a]
        for l in (a, b):
            assert all(t["event"] in groups[l] for t in books[l]["orders"])
            assert len(books[l]["orders"]) == books[l]["trades"]
        result[a+"_"+b] = coverage.trace(books[a], books[b], groups[a]-groups[b])
    assert result["full_paired"] == ref
    assert isclose(result["full_warm"]["delta"], result["full_paired"]["delta"] +
                   result["paired_both"]["delta"]-result["warm_both"]["delta"], abs_tol=1.e-6)
    return result


def main(root):
    target = root/"okx26-mac-v6-support-overlap.json.gz"
    if target.exists():
        raise FileExistsError(target)
    files = [(draw.SOURCE, draw.SHA), (grid.SOURCE, grid.SHA), (support.SOURCE, support.SHA),
             (panel.ORIGINAL, panel.DIGEST), (h.verify.FILE, h.verify.DIGEST), (h.SOURCE, h.SHA),
             (release.prior.SECOND_FILE, release.prior.SECOND_SHA), (edge.receipts.SOURCE, edge.receipts.SHA)]
    new, mask, cov, old, scan, first, frontier, v5 = [m.p.archive(*src) for src in files]
    result = {k: new[k] for k in ("windows", "risk", "costs", "versions", "runtime", "max_dd", "target")}
    assert result["windows"] == mask["windows"] == cov["windows"] == old["windows"]
    for r in (mask, cov, old, first, frontier, v5):
        assert all(result[k] == r[k] for k in ("risk", "costs", "versions"))
    assert scan["reference_risk"] == result["risk"] and old["inherited"] == h.verify.DIGEST
    sources = dict(new["sources"])
    for f in map(Path, (__file__, draw.__file__, grid.__file__, panel.__file__, coverage.__file__, h.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    keys = mask["keys"]
    result.update(sources=sources, periods={}, keys=keys, locked=mask["locked"],
                  inputs=list(dict.fromkeys([*new["inputs"], *(sig for _, sig in files)])))
    original = {**old["periods"], **scan["periods"]}
    for n in h.NAMES:
        records = cov["periods"][n]["records"]
        groups = cells(records, mask["selection"][n]["proof"])
        assert groups["warm"]-groups["both"] == set(mask["selection"][n]["missing"])
        before, after = original[n], new["periods"][n]
        past = coverage.compare_panel(before)
        assert past == cov["periods"][n]["comparison"]
        now = coverage.compare_panel(after)
        same = {l: contrast(before[l], after[l]) for l in h.CLOCKS}
        output = result["periods"][n] = dict(before=past, after=now, same=same, details={},
                                             cells={k: sorted(v) for k, v in groups.items()})
        output["paired_warm"] = contrast(before["matched"], after["all"])
        for k in keys:
            if n == h.prior.NAME:
                base = {l: first["accounts"][l][k] for l in h.CLOCKS}
            elif k == edge.V5:
                base = {l: v5["periods"][n][l][k]["base"] for l in h.CLOCKS}
            else:
                base = {l: frontier["periods"][n][l]["accounts"][k]["base"] for l in h.CLOCKS}
            current = {l: after[l][k] for l in h.CLOCKS}
            for l in h.CLOCKS:
                assert all(base[l][field] == before[l][k][field] for field in ("end", "max_dd", "trades"))
            books = dict(full=base["all"], paired=base["matched"], warm=current["all"], both=current["matched"])
            evidence = bridge(groups, books, cov["periods"][n]["accounts"][k]["effects"])
            fields = ("win", "trades", "end", "max_dd", "components")
            evidence["controls"] = {name: {l: {f: row[f] for f in fields} for l, row in data.items()}
                                    for name, data in (("before", base), ("after", current))}
            output["details"][k] = evidence
        print(n, len(before["all"]), len(keys), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

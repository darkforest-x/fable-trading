"""Attribute first and worst drawdowns without creating new portfolio paths.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_support_drawdown <directory>
Read only archived sizes. A role is assigned once at admission, including
same-time exits and priorities. Signs refer to cumulative net contribution,
not unrealized income alone. The final 24 hours never enter a selection.
"""
from math import fsum, isclose
from pathlib import Path
import sys

import numpy as np

from . import mac_v6_support_grid as panel
from . import mac_v6_window_edges as edge

m, h = panel.m, panel.h
SOURCE = m.p.ROOT/"exp-spike-mac-v6-support-grid-okx26-20261220-v1"/"okx26-mac-v6-support-grid.json.gz"
SHA = "325ff68de008c944ead9165393d08c73841eb5a482202173a7d70c20e4b37c21"


def ledger(fills, lookup):
    """Use original fill order. A final exit frees the seat before the next quote."""
    active, orders = {}, {}
    last = -1
    for v in fills:
        k, i = v["event"], v["i"]
        t = lookup[k]
        assert k not in orders and last <= i == t["i"] < t["last"]
        active = {e: z for e, z in active.items() if z > i}
        assert len(active) < 2 and all(lookup[e]["symbol"] != t["symbol"] for e in active)
        net = .5*v["risk"]*fsum(leg["net"] for leg in t["legs"])
        if "net" in v:
            assert isclose(v["net"], net, abs_tol=1.e-6)
        orders[k] = dict(v, net=net, peer=next(iter(active), None), symbol=t["symbol"], side=t["side"],
                         last=t["last"], model=t["model"], time=t["time"])
        active[k] = t["last"]
        last = i
    return orders


def interval(nav, orders, paths, grid, high, low):
    """Signed point contributions sum to peak-to-trough drawdown including offsets."""
    assert 0 <= high < low < len(nav) and nav[high] > nav[low] > 0.
    terms = {}
    for k, v in orders.items():
        i, z = v["i"], v["last"]
        if z <= high or i > low:
            continue
        path = paths[k]
        assert len(path) == z-i+1
        left = float(path[high-i])*v["risk"] if i <= high else 0.
        right = float(path[min(z, low)-i])*v["risk"]
        factor = 100./nav[high]
        terms[k] = dict(second=v["peer"] is not None, carried=i <= high,
                        points=(left-right)*factor, positive=(max(left, 0)-max(right, 0))*factor,
                        negative=(min(left, 0)-min(right, 0))*factor, left=left, right=right)
    points = 100*(1-nav[low]/nav[high])
    assert isclose(fsum(t["points"] for t in terms.values()), points, abs_tol=1.e-7)
    assert isclose(fsum(t["positive"]+t["negative"] for t in terms.values()), points, abs_tol=1.e-7)
    def part(field):
        return fsum(t["points"] for t in terms.values() if t[field])
    return dict(peak=grid[high], trough=grid[low], peak_nav=nav[high], trough_nav=nav[low], points=points,
                second=part("second"), carried=part("carried"), positive=fsum(t["positive"] for t in terms.values()),
                largest=max(terms, key=lambda k: terms[k]["points"]), terms=terms)


def first_pair(nav):
    """Use the running peak only through the first violation. Equality is a breach."""
    first = np.flatnonzero(1.-nav/np.maximum.accumulate(nav) >= m.src.MAX_DD)
    if not len(first):
        return None
    j = int(first[0])
    return int(nav[:j+1].argmax()), j


def analyze(account, audit, lookup, paths, grid, market):
    if audit["cached"]:
        fills = account["orders"]
    else:
        fills = audit["orders"]
        assert panel.panel.digest(fills) == account["fills_sha"]
    orders = ledger(fills, lookup)
    nav = edge.reconstruct(dict(account, orders=list(orders.values())), lookup, paths, market, grid)
    crossing = edge.crossings(grid, nav)
    assert crossing["terminal"] == (h.within(account) and account["end"] > m.TARGET)
    first = first_pair(nav)
    assert (first is None) == h.within(account)
    worst = interval(nav, orders, paths, grid, account["high"], account["low"])
    breach = interval(nav, orders, paths, grid, *first) if first else None
    assert crossing["first_breach"] == (breach["trough"] if breach else None)
    assert grid[-1]-grid[-289] == edge.DAY
    best = max(orders, key=lambda k: orders[k]["net"])
    base = {f: account[f] for f in ("trades", "win", "components", "max_dd", "end")}
    return dict(base, orders=orders, first=breach, worst=worst, crossing=crossing, top=best,
                before_day=nav[-289], day_change=nav[-1]-nav[-289], stress=audit["intrabar"]["wick_dd"])


def main(root):
    target = root/"okx26-mac-v6-support-drawdown.json.gz"
    if target.exists():
        raise FileExistsError(target)
    raw = m.p.archive(SOURCE, SHA)
    warm = m.p.archive(panel.SOURCE, panel.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == raw[k] == warm[k] for k in ("risk", "costs", "versions"))
    sources = dict(raw["sources"])
    for f in map(Path, (__file__, panel.__file__, panel.panel.__file__, edge.__file__, m.__file__,
                        m.frozen.exact.limit.hull.__file__, h.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    passes = raw["changes"]["recent"]["all"]["passed"]
    assert len(passes) == 17 and set(passes) == raw["blockers"].keys()
    locked = raw["folds"]["recent"]["key"]
    assert locked == warm["locked"] and raw["windows"] == warm["windows"]
    keys = [h.prior.V5, locked, *passes]
    assert len(set(keys)) == len(keys)
    result.update(inputs=[*raw["inputs"], SHA], sources=sources, windows=raw["windows"],
                  keys=keys, retrospective=passes, locked=locked, runtime=raw["runtime"])
    for n in h.NAMES:
        if n == h.prior.NAME:
            _, (book, market, grid, _, _) = h.prior.source.earlier()
        else:
            original, _, broad, market, grid = start(n)
            book = m.policy.weeks.recover(original, broad, daily["periods"][n]["added"])
        assert [grid[288], grid[-1]] == raw["windows"][n] and np.all(np.diff(grid) == m.o.FIVE)
        info = warm["selection"][n]
        enabled = {k for k, v in info["proof"].items() if v["keep"]}
        selected = m.rule.source.pc.subset(book, enabled)
        output = result["periods"][n] = {}
        for label, group in m.chain.cc.groups(selected["tickets"]):
            lookup = {t["event"]: t for t in group}
            assert len(group) == len(lookup)
            assert lookup.keys() == (enabled if label == "all" else enabled-set(info["missing"]))
            paths, rows = {}, {}
            for key in keys:
                account = raw["periods"][n][label][key]
                assert account["slots"] == 2 and not account["insolvent"]
                rows[key] = analyze(account, raw["verified"][n][label][key], lookup, paths, grid, market)
                if label == "all" and key in passes:
                    assert (rows[key]["first"] is not None) == (n in raw["blockers"][key]["breached"])
            output[label] = rows
        assert set(output) == set(h.CLOCKS)
        print(n, len(keys)*len(output), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

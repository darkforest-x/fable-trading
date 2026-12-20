"""Count separated losses on unchanged Mac native receipts, without re-entry or resizing.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_risk_recurrence <directory>
A local high belongs to this diagnostic only. The actual high, balance,
funded tickets, holding intervals, cost and all final outcomes are immutable.
"""
from math import isclose
from pathlib import Path
import sys

import numpy as np

from . import mac_v6_support_drawdown as draw

m, h, edge = draw.m, draw.h, draw.edge
SOURCE = m.p.ROOT/"exp-spike-mac-v6-support-drawdown-okx26-20261220-v1"/"okx26-mac-v6-support-drawdown.json.gz"
SHA = "7065f2035f08f89e2dd892c04d17eea951b2b1804ed2d72771933fda67b00b9d"


def flat_indices(orders, n):
    """Final release excludes its close. A new admission there cancels the flat mark."""
    change = np.zeros(n, dtype=int)
    for v in orders.values():
        i, j = v["i"], v["last"]
        assert 0 < i < j < n
        change[i] += 1
        change[j] -= 1
    used = change.cumsum()
    assert used[0] == used[-1] == 0 and 0 <= used.min() <= used.max() <= 2
    return np.flatnonzero(used == 0)


def separated(nav, flat):
    """Earliest finish permits the most remaining intervals. Check also by latest start."""
    assert len(nav) > 1 and np.isfinite(nav).all() and nav.min() > 0
    assert flat[0] == 0 and flat[-1] == len(nav)-1 and np.all(np.diff(flat) > 0)
    start, forward = 0, []
    while (pair := draw.first_pair(nav[start:])) is not None:
        high, low = (start+i for i in pair)
        start = int(flat[flat.searchsorted(low)])
        forward.append((high, low, start))
    end, backward = len(nav)-1, []
    while end:
        group = nav[:end+1]
        future_low = np.minimum.accumulate(group[::-1])[::-1]
        possible = np.flatnonzero(1.-future_low/group >= m.src.MAX_DD)
        if not len(possible):
            break
        last = int(possible[-1])
        trough = last+int(group[last:].argmin())
        end = int(flat[flat.searchsorted(last, side="right")-1])
        assert end <= last < trough
        backward.append((end, last, trough))
    assert len(forward) == len(backward)
    return forward, backward


def check(account, lookup, paths, market, grid):
    orders = account["orders"]
    for k, v in orders.items():
        t = lookup[k]
        assert (v["last"], v["time"], v["symbol"], v["side"]) == (t["last"], t["time"], t["symbol"], t["side"])
    nav = edge.reconstruct(dict(account, orders=list(orders.values()), insolvent=False,
                                high=int(grid.searchsorted(account["worst"]["peak"])),
                                low=int(grid.searchsorted(account["worst"]["trough"]))),
                           lookup, paths, market, grid)
    flat = flat_indices(orders, len(grid))
    episodes, reverse = separated(nav, flat)
    assert bool(episodes) == bool(account["first"])
    used, records = set(), []
    for high, low, after in episodes:
        interval = draw.interval(nav, orders, paths, grid, high, low)
        assert used.isdisjoint(interval["terms"])
        used.update(interval["terms"])
        if not records:
            assert interval == account["first"]
        records.append(dict(interval, flat_at=grid[after]))
    half = (len(grid)-1+288)//2
    assert 2*grid[half] == grid[288]+grid[-1]
    tail = nav[half:]
    dd = float((1.-tail/np.maximum.accumulate(tail)).max())
    assert dd <= account["max_dd"]+1.e-9
    assert (dd >= m.src.MAX_DD) == bool(reverse and reverse[0][1] >= half)
    assert isclose(nav[-1], account["end"], abs_tol=1.e-6)
    out = {k: account[k] for k in ("trades", "win", "components", "max_dd", "end", "stress")}
    return dict(out, events=records, midpoint=grid[half], tail_dd=dd,
                reverse=[dict(flat_at=grid[j], latest=grid[u], trough=grid[v]) for j, u, v in reverse])


def main(root):
    target = root/"okx26-mac-v6-risk-recurrence.json.gz"
    if target.exists():
        raise FileExistsError(target)
    archive = m.p.archive(SOURCE, SHA)
    warm = m.p.archive(draw.panel.SOURCE, draw.panel.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == archive[k] == warm[k] for k in ("risk", "costs", "versions"))
    sources = dict(archive["sources"])
    for f in map(Path, (__file__, draw.__file__, edge.__file__, m.__file__, m.frozen.exact.limit.hull.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update({k: archive[k] for k in ("windows", "keys", "locked", "retrospective", "runtime")})
    result.update(inputs=[*archive["inputs"], SHA], sources=sources, limit=m.src.MAX_DD)
    for n in h.NAMES:
        if n == h.prior.NAME:
            _, (book, market, grid, _, _) = h.prior.source.earlier()
        else:
            original, _, broad, market, grid = start(n)
            book = m.policy.weeks.recover(original, broad, daily["periods"][n]["added"])
        assert [grid[288], grid[-1]] == archive["windows"][n] and np.all(np.diff(grid) == m.o.FIVE)
        enabled = {k for k, v in warm["selection"][n]["proof"].items() if v["keep"]}
        selected = m.rule.source.pc.subset(book, enabled)
        output = result["periods"][n] = {}
        for l, group in m.chain.cc.groups(selected["tickets"]):
            lookup = {t["event"]: t for t in group}
            assert len(group) == len(lookup)
            paths = {}
            output[l] = {k: check(archive["periods"][n][l][k], lookup, paths, market, grid) for k in result["keys"]}
        assert set(output) == set(h.CLOCKS)
        print(n, sum(len(a["events"]) for a in output["all"].values()), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

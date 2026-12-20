"""Read UTC three-month marks inside unchanged six-month Mac account paths.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_quarter_marks <directory>
This is a historical checkpoint, not a shorter backtest. No position is
liquidated, no contract reselected and no equity or high water reset.
"""
from datetime import datetime, timezone
from math import fsum, isclose
from pathlib import Path
import sys

import numpy as np

from . import mac_v6_first_loss as source

original, m = source.original, source.m
edge, history, previous = original.edge, original.history, original.previous


def anniversary(start):
    """UTC calendar month, not a fixed bar count. Fail on unsupported month ends."""
    d = datetime.fromtimestamp(start/1000, timezone.utc)
    year, month = divmod(d.month-1+3, 12)
    return int(d.replace(year=d.year+year, month=month+1).timestamp()*1000)


def mark_leg(t, leg, order, prices, rates, cut):
    """Read booked charges only for closed legs. Open marks use the prefix through cut."""
    i = t["i"]
    assert i <= cut and len(prices) == len(rates) == cut+1 and t["price"] == prices[i]
    if leg["j"] <= cut:
        return {f: leg[f]*order["risk"]*.5 for f in m.src.FIELDS}
    units = order["units"]*.5
    gross = t["side"]*(prices[cut]-prices[i])*units
    fees = units*prices[i]*m.c.TAKER
    friction = units*prices[i]*m.c.SLIP
    funding = units*t["side"]*float(np.dot(prices[i+1:], rates[i+1:]))
    return dict(gross=gross, fees=fees, friction=friction, funding=funding,
                net=gross-fees-friction-funding)


def snapshot(account, lookup, cache, market, grid, cut):
    """Compare original additive account marks against a separate per-leg checkpoint."""
    nav = edge.reconstruct(account, lookup, cache, market, grid)
    dd, peak, trough = m.c.drawdown(nav[:cut+1])
    assert dd <= account["max_dd"]+1.e-9 and nav[0] == m.c.CAPITAL
    entries, active = {}, []
    for v in account["orders"]:
        if v["i"] > cut:
            continue
        k = v["event"]
        t = lookup[k]
        prices, rates = market[t["symbol"]]
        assert t["i"] == v["i"] and k not in entries and len(t["legs"]) == 2
        entries[k] = [mark_leg(t, leg, v, prices[:cut+1], rates[:cut+1], cut) for leg in t["legs"]]
        active.extend(leg["key"] for leg in t["legs"] if leg["j"] > cut)
    parts = {f: fsum(v[f] for legs in entries.values() for v in legs) for f in m.src.FIELDS}
    assert isclose(parts["net"]+m.c.CAPITAL, nav[cut], abs_tol=1.e-6)
    later = edge.split(grid, nav, int(grid[cut]), int(grid[-1]))
    assert isclose(max(dd, later["carried_dd"]), account["max_dd"], abs_tol=1.e-9)
    assert isclose(later["change"]+parts["net"], account["components"]["net"], abs_tol=1.e-6)
    first = dict(entries=entries, trades=len(entries), open_legs=active, end=float(nav[cut]), components=parts,
                 wins=sum(fsum(v["net"] for v in legs) > 0 for legs in entries.values()),
                 max_dd=dd, high_time=int(grid[peak]), low_time=int(grid[trough]), highest=float(nav[:cut+1].max()))
    full = {k: account[k] for k in ("trades", "win", "end", "max_dd", "components")}
    return dict(first=first, later=later, full=full)


def main(root):
    target = root/"okx26-mac-v6-quarter-marks.json.gz"
    if target.exists():
        raise FileExistsError(target)
    ref = m.p.archive(source.SOURCE, source.SHA)
    early = m.p.archive(history.SOURCE, history.SHA)
    old = m.p.archive(previous.SECOND_FILE, previous.SECOND_SHA)
    v5 = m.p.archive(edge.receipts.SOURCE, edge.receipts.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == doc[k] for doc in (ref, early, old, v5, daily) for k in ("versions", "risk", "costs"))
    sources = dict(ref["sources"])
    for f in map(Path, (original.__file__, edge.__file__, m.c.__file__, m.frozen.exact.limit.hull.__file__,
                        m.policy.weeks.__file__, history.prior.source.__file__)):
        assert sources[f.name] == m.o.sha(f)
    for f in map(Path, (__file__, source.__file__, edge.cal.__file__)):
        sources[f.name] = m.o.sha(f)
    result.update(sources=sources, inputs=[*ref["inputs"], source.SHA], windows=ref["windows"], keys=ref["keys"],
                  locked=ref["locked"], hindsight=ref["hindsight"], cuts={}, periods={})
    for name in history.NAMES:
        if name == history.prior.NAME:
            _, (book, market, grid, _, _) = history.prior.source.earlier()
        else:
            raw, _, broad, market, grid = start(name)
            book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
        assert result["windows"][name] == [grid[288], grid[-1]] and np.all(np.diff(grid) == m.o.FIVE)
        at = anniversary(int(grid[288]))
        cut = int(grid.searchsorted(at))
        assert grid[cut] == at and anniversary(at) == grid[-1]
        result["cuts"][name] = at
        groups = dict(m.chain.cc.groups(book["tickets"]))
        history.prior.early.paired(groups)
        output = result["periods"][name] = {}
        for label, items in groups.items():
            lookup = {t["event"]: t for t in items}
            output[label], cache = {}, {}
            for key in result["keys"]:
                if name == history.prior.NAME:
                    account = early["accounts"][label][key]
                elif key == edge.V5:
                    account = v5["periods"][name][label][key]["base"]
                else:
                    account = old["periods"][name][label]["accounts"][key]["base"]
                assert all(account[k] == ref["periods"][name][label][key][k] for k in ("trades", "win", "end", "max_dd"))
                output[label][key] = snapshot(account, lookup, cache, market, grid, cut)
        print(name, round(output["all"][ref["locked"]]["first"]["end"], 2), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

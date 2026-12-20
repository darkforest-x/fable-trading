"""Measure original-stop exposure on the archived two-seat Mac paths.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_stop_distance <directory>
No simulated replacement fills. Mark each open half from its current close
to its original stop including exit costs, even after a protection notice.
"""
from collections import defaultdict
from math import fsum, isclose
from pathlib import Path
import sys

import numpy as np

from . import mac_v6_prior_grid as history
from . import mac_v6_window_edges as edge

m, previous = edge.m, edge.previous
LIMIT = m.src.MAX_DD
EXIT = m.c.TAKER+m.c.SLIP


def distance(side, mark, stop, units):
    """Exit budget per open half, including market fees and slippage at the stop."""
    if side not in (-1, 1) or stop <= 0 or units <= 0:
        raise ValueError("Invalid original stop inputs")
    return units*(side*(mark-stop)+stop*EXIT)


def exposures(orders, lookup, market, length):
    """From each entry through the last close preceding the half's native exit."""
    totals = np.zeros(length)
    halves, runners = np.zeros((2, length), dtype=int)
    admissions = defaultdict(list)
    for order in orders:
        k, i = order["event"], order["i"]
        admissions[i].append(k)
        t = lookup[k]
        a, b = sorted(t["legs"], key=lambda leg: leg["key"].rsplit("/", 1)[-1])
        assert i == t["i"] < a["j"] <= b["j"] == t["last"] < length
        if a["j"] < b["j"]:
            assert a["reason"] == 4
            runners[a["j"]:b["j"]] += 1
        prices = market[t["symbol"]][0]
        assert t["price"] == prices[i] and isclose(t["risk"], t["side"]*(t["price"]-t["stop"]))
        for leg in (a, b):
            span = slice(i, leg["j"])
            totals[span] += distance(t["side"], prices[span], t["stop"], order["units"]*.5)
            halves[span] += 1
    assert np.isfinite(totals).all() and halves.max() <= 4 and halves[-1] == 0
    assert np.all(halves >= runners) and np.all(totals[halves == 0] == 0)
    assert list(admissions) == sorted(admissions)
    return dict(admissions), totals, halves, runners


def snapshots(orders, lookup, market, grid, entries, totals, halves, runners):
    """Recheck every admission and diagnostic time using only then-released exits."""
    notices, quotes = defaultdict(list), defaultdict(list)
    for order in orders:
        key = order["event"]
        quotes[order["i"]].append((key, order["units"]))
        for leg in lookup[key]["legs"]:
            notices[leg["j"]].append(key)
    assert max(entries) < len(grid)
    held, out = {}, {}
    for i in sorted(quotes.keys() | notices.keys() | entries):
        for key in notices[i]:
            held[key][1] -= 1
            if not held[key][1]:
                del held[key]
        for key, units in quotes[i]:
            assert key not in held
            held[key] = [units, 2]
        if i not in entries:
            continue
        info = {}
        for key, (units, count) in held.items():
            t = lookup[key]
            price = float(market[t["symbol"]][0][i])
            size = units*count*.5
            delta = size*t["side"]*(price-t["stop"])
            fees = size*t["stop"]*m.c.TAKER
            slip = size*t["stop"]*m.c.SLIP
            info[key] = dict(halves=count, mark=price, stop=t["stop"], side=t["side"], units=size,
                             price_move=delta, fees=fees, slippage=slip, distance=delta+fees+slip)
        assert len(info) <= 2 and sum(row["halves"] for row in info.values()) == halves[i]
        assert sum(row["halves"] == 1 for row in info.values()) == runners[i]
        assert isclose(fsum(row["distance"] for row in info.values()), totals[i], abs_tol=1.e-7)
        out[i] = info
    assert not held
    return out


def trace(nav, admissions, totals, halves, limit=LIMIT):
    """Only completed marks count. Locate the last admission strictly before failure."""
    peaks = np.maximum.accumulate(nav)
    drawdown = 1.-nav/peaks
    projected = 1.-(nav-totals)/peaks
    assert 0 < limit < 1 and len(nav) == len(totals) == len(halves)
    fail = np.flatnonzero(drawdown >= limit)
    stop = int(fail[0]) if len(fail) else len(nav)
    before = [i for i in sorted(admissions) if i < stop]
    assert before
    alerts = np.flatnonzero((projected[:stop] >= limit) & (halves[:stop] > 0))
    warnings = [i for i in before if projected[i] >= limit]
    last = before[-1]
    result = dict(breach=stop if len(fail) else None, simultaneous=admissions.get(stop, []),
                  last=last, last_warning=bool(projected[last] >= limit),
                  first_warning=int(alerts[0]) if len(alerts) else None,
                  first_entry_warning=warnings[0] if warnings else None,
                  warned_entries=len(warnings), entries_before=len(before),
                  worst_entry=max(before, key=lambda i: projected[i]),
                  worst=int(np.argmax(projected[:stop])))
    if len(fail):
        # Reconcile the equity margin, not a counterfactual exit or a different account.
        residual = nav[last]-totals[last]-(1.-limit)*peaks[last]
        path = nav[stop]-(nav[last]-totals[last])
        raised = (peaks[stop]-peaks[last])*(1.-limit)
        actual = nav[stop]-(1.-limit)*peaks[stop]
        assert isclose(residual+path-raised, actual, abs_tol=1.e-7) and actual <= 1.e-7
        result.update(peak=int(nav[:stop+1].argmax()), entry_margin=residual, later_difference=path,
                      floor_increase=raised, final_margin=actual,
                      needs_new_peak=bool(1.-nav[stop]/peaks[last] < limit))
    return result, peaks, projected


def inspect(account, lookup, market, grid, cache):
    nav = edge.reconstruct(account, lookup, cache, market, grid)
    entries, totals, halves, runners = exposures(account["orders"], lookup, market, len(grid))
    trace_row, peaks, pressure = trace(nav, entries, totals, halves)
    assert (trace_row["breach"] is not None) == (account["max_dd"] >= LIMIT)
    selected = entries.keys() | {trace_row[k] for k in ("breach", "peak", "first_warning", "worst")
                                 if trace_row.get(k) is not None}
    points = snapshots(account["orders"], lookup, market, grid, selected, totals, halves, runners)
    records = {}
    for i in sorted(points):
        if i in entries:
            same = [v for v in account["orders"] if v["i"] == i]
            assert entries[i] == [v["event"] for v in same]
            pre = same[0]["equity"]
            for order in same:
                assert isclose(order["equity"], pre, abs_tol=1.e-6)
                pre -= order["units"]*lookup[order["event"]]["price"]*EXIT
            assert isclose(pre, nav[i], abs_tol=1.e-6)
        records[str(i)] = dict(time=int(grid[i]), equity=nav[i], peak=peaks[i], drawdown=1.-nav[i]/peaks[i],
                               pressure=pressure[i], distance=totals[i], runners=runners[i],
                               entries=entries.get(i, []), active=points[i])
    summary = {k: account[k] for k in ("end", "max_dd", "trades", "win", "components")}
    return dict(base=summary, trace=trace_row, points=records)


def main(root):
    target = root/"okx26-mac-v6-stop-distance.json.gz"
    if target.exists():
        raise FileExistsError(target)
    first = m.p.archive(history.SOURCE, history.SHA)
    old = m.p.archive(previous.SECOND_FILE, previous.SECOND_SHA)
    v5 = m.p.archive(edge.receipts.SOURCE, edge.receipts.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == doc[k] for doc in (first, old, v5, daily) for k in ("versions", "risk", "costs"))
    assert old["windows"] == v5["windows"] and first["locked"] == old["locked"]
    assert first["hindsight"] == old["hindsight"]
    keys = [edge.V5, old["locked"], *old["hindsight"]]
    assert len(set(keys)) == 8 and set(first["accounts"]["all"]) == set(keys)
    files = map(Path, [__file__, edge.__file__, m.c.__file__, m.frozen.exact.limit.hull.__file__,
                       m.policy.weeks.__file__, history.prior.source.__file__])
    result.update(inputs=list(dict.fromkeys([*first["inputs"], *old["inputs"], history.SHA, previous.SECOND_SHA,
                                              edge.receipts.SHA, m.policy.weeks.SHA])),
                  sources={v.name: m.o.sha(v) for v in files}, windows={**first["windows"], **old["windows"]},
                  keys=keys, locked=old["locked"], hindsight=old["hindsight"], max_dd=LIMIT, target=m.TARGET)
    assert first["sources"]["capital.py"] == result["sources"]["capital.py"]
    for name in history.NAMES:
        if name == history.prior.NAME:
            _, (book, market, grid, _, _) = history.prior.source.earlier()
        else:
            raw, _, broad, market, grid = start(name)
            book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
        assert list(result["windows"][name]) == [grid[288], grid[-1]] and np.all(np.diff(grid) == m.o.FIVE)
        groups = dict(m.chain.cc.groups(book["tickets"]))
        history.prior.early.paired(groups)
        output = result["periods"][name] = {}
        for label in history.CLOCKS:
            lookup = {r["event"]: r for r in groups[label]}
            assert len(lookup) == len(groups[label])
            output[label], cache = {}, {}
            for key in keys:
                if name == history.prior.NAME:
                    account = first["accounts"][label][key]
                elif key == edge.V5:
                    account = v5["periods"][name][label][key]["base"]
                else:
                    account = old["periods"][name][label]["accounts"][key]["base"]
                output[label][key] = inspect(account, lookup, market, grid, cache)
        print(name, sum(r["trace"]["breach"] is not None for r in output["all"].values()), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

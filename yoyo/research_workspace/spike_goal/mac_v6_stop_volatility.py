"""Attribute original Mac results to volatility measured in initial-stop units.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_stop_volatility <directory>
No allocation, threshold, tuning or new execution. Reconcile each original
account before comparing the admission-time observation to historical labels.
"""
from hashlib import sha256
from math import fsum, isclose, log, sqrt
from pathlib import Path
import sys

import numpy as np

from . import mac_v6_stop_distance as original
from . import mac_v6_support_drawdown as attribution

m, history, edge = original.m, original.history, original.edge
previous = edge.previous
STRESS = "2/8@2x19"


def feature(times, prices, at, side, price, stop):
    """289 M5 closes ending at the entry quote, giving 288 realized log returns."""
    if (len(times) != 289 or len(prices) != 289 or times[-1] != at
            or not np.all(np.diff(times) == m.o.FIVE) or at % m.o.FIVE):
        raise ValueError("Expected one day ending exactly at the M5 quote")
    if (side not in (-1, 1) or not np.isfinite([price, stop]).all() or stop <= 0
            or prices[-1] != price or not np.isfinite(prices).all() or min(prices) <= 0
            or side*(price-stop) <= 0):
        raise ValueError("Missing prices or invalid protective stop")
    width = abs(price-stop)/price
    rv = sqrt(fsum(log(b/a)**2 for a, b in zip(prices[:-1], prices[1:])))
    assert isclose(rv, np.linalg.norm(np.diff(np.log(prices))), abs_tol=1.e-12)
    digest = sha256(np.asarray(prices, dtype="<f8").tobytes()).hexdigest()
    return dict(rv=rv, width=width, ratio=rv/width, start=int(times[0]), digest=digest,
                time=int(at), price=price, stop=stop, side=side)


def ranks(values):
    """Average rank for ties, with no jitter for trades outside the peak-to-trough interval."""
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite comparison")
    _, inverse, sizes = np.unique(values, return_inverse=True, return_counts=True)
    return (sizes.cumsum()-(sizes-1)/2)[inverse]


def association(rows, key):
    if len(rows) < 2:
        return None
    x, y = [ranks([r[k] for r in rows]) for k in ("ratio", key)]
    if np.ptp(x) == 0 or np.ptp(y) == 0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def summarize(rows):
    corrs = {k: association(rows, k) for k in ("gross", "net", "cost", "points")}
    return dict(n=len(rows), wins=sum(r["net"] > 0 for r in rows),
                median=float(np.median([r["ratio"] for r in rows])) if rows else None,
                pnl=fsum(r["risk"]*r["net"] for r in rows),
                points=fsum(r["points"] for r in rows), correlations=corrs)


def inspect(account, lookup, market, grid, paths, known):
    # Freeze features for the recorded entries without reading their future marks.
    for v in account["orders"]:
        k, i = v["event"], v["i"]
        t = lookup[k]
        assert t["i"] == i and i >= 288 and grid[i] == t["time"]
        if k not in known:
            window = slice(i-288, i+1)
            prices = market[t["symbol"]][0][window]
            data = feature(grid[window], prices, t["time"], t["side"], t["price"], t["stop"])
            assert isclose(t["risk"], data["width"]*data["price"])
            known[k] = dict(data, symbol=t["symbol"], model=t["model"])
    orders = attribution.ledger(account["orders"], lookup)
    nav = edge.reconstruct(account, lookup, paths, market, grid)
    high, low = account["high"], account["low"]
    dd = attribution.interval(nav, orders, paths, grid, high, low)
    rows = {}
    for k, order in orders.items():
        fields = {f: .5*fsum(leg[f] for leg in lookup[k]["legs"]) for f in m.src.FIELDS}
        cost = fsum(fields[f] for f in ("fees", "friction", "funding"))
        assert isclose(fields["net"], fields["gross"]-cost, abs_tol=1.e-10)
        assert isclose(fields["net"]*order["risk"], order["net"], abs_tol=1.e-6)
        points = dd["terms"][k]["points"] if k in dd["terms"] else 0.
        rows[k] = dict(known[k], **fields, risk=order["risk"], cost=cost, points=points,
                       peer=order["peer"], second=order["peer"] is not None)
    stats = {"all": summarize(list(rows.values()))}
    for role, paired in (("first", False), ("second", True)):
        stats[role] = summarize([v for v in rows.values() if v["second"] == paired])
    assert isclose(stats["second"]["points"], dd["second"], abs_tol=1.e-7)
    assert isclose(stats["all"]["points"], account["max_dd"]*100, abs_tol=1.e-7)
    assert isclose(stats["all"]["pnl"]+m.c.CAPITAL, account["end"], abs_tol=1.e-6)
    assert (stats["all"]["n"], stats["all"]["wins"]) == (account["trades"], account["win"])
    ref = {k: account[k] for k in ("components", "max_dd", "end", "trades", "win")}
    return dict(ref, rows=rows, groups=stats, peak=dd["peak"], trough=dd["trough"])

def main(root):
    target = root/"okx26-mac-v6-stop-volatility.json.gz"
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
    keys = [edge.V5, old["locked"], STRESS]
    assert len(set(keys)) == 3 and set(keys) <= first["accounts"]["all"].keys() and STRESS in old["hindsight"]
    files = map(Path, [__file__, attribution.__file__, original.__file__, edge.__file__, m.c.__file__, m.frozen.exact.limit.hull.__file__,
                       m.policy.weeks.__file__, history.prior.source.__file__])
    result.update(inputs=list(dict.fromkeys([*first["inputs"], *old["inputs"], history.SHA, previous.SECOND_SHA,
                                              edge.receipts.SHA, m.policy.weeks.SHA])),
                  sources={v.name: m.o.sha(v) for v in files}, windows={**first["windows"], **old["windows"]},
                  keys=keys, locked=old["locked"], hindsight=[STRESS], max_dd=m.src.MAX_DD, target=m.TARGET)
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
            output[label], cache, known = {}, {}, {}
            for key in keys:
                if name == history.prior.NAME:
                    account = first["accounts"][label][key]
                elif key == edge.V5:
                    account = v5["periods"][name][label][key]["base"]
                else:
                    account = old["periods"][name][label]["accounts"][key]["base"]
                output[label][key] = inspect(account, lookup, market, grid, cache, known)
        print(name, sum(r["trades"] for r in output["all"].values()), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

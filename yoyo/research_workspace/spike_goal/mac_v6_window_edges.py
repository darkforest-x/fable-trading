"""Attribute two archived Mac accounts to their shared time and their two edges.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_window_edges <directory>
Only native signed marks multiplied by archived sizes are used. No new trades,
equity resets, endpoint choices or handoffs between accounts are allowed.
"""
from math import fsum, isclose
from pathlib import Path
import sys

import numpy as np

from . import mac_clock_attribution as attribution
from . import mac_v6_maker_touch as quotes
from . import mac_v6_paired_gap as receipts
from . import mac_v6_second_frontier as previous

m, cal = previous.m, attribution.cal
LEFT, RIGHT = attribution.LEFT, attribution.RIGHT
DAY = 288*m.o.FIVE
V5 = "8/8@2x1"


def crossings(times, values, threshold=m.TARGET, limit=m.src.MAX_DD):
    """Strict joint crossings use only the peak accumulated to each timestamp."""
    assert len(times) == len(values) and len(values) and np.min(values) > 0
    running = 1.-values/np.maximum.accumulate(values)
    dd = np.maximum.accumulate(running)
    above = values > threshold
    active = above & (dd < limit)
    winners, issues = np.flatnonzero(active), np.flatnonzero(dd >= limit)
    rejected = np.flatnonzero(~active)
    return dict(first=times[winners[0]] if len(winners) else None,
                last=times[winners[-1]] if len(winners) else None,
                last_failure=times[rejected[-1]] if len(rejected) else None,
                first_breach=times[issues[0]] if len(issues) else None,
                counts=int(active.sum()), above=int(above.sum()), terminal=bool(active[-1]),
                entries=int(active[0])+int((~active[:-1] & active[1:]).sum()),
                final_run=int(len(times)-(rejected[-1]+1 if len(rejected) else 0)))


def split(times, nav, start, end):
    """Keep the incoming high water mark separate from the local peak."""
    i, j = map(int, times.searchsorted([start, end]))
    assert times[i] == start and times[j] == end and i < j
    sample = nav[i:j+1]
    local, a, b = m.c.drawdown(sample)
    running = np.maximum.accumulate(nav[:j+1])[i:]
    trough = int((1.-sample/running).argmax())+i
    high = int(nav[:trough+1].argmax())
    carried = float(1.-nav[trough]/nav[high])
    assert carried+1.e-12 >= local
    return dict(cal.segment(times, nav, start, end), local_dd=local, local_peak=times[i+a],
                local_trough=times[i+b], carried_dd=carried, carried_peak=times[high],
                carried_trough=times[trough], incoming_peak=float(running[0]),
                open_peak=float(nav[high]), low=float(nav[trough]), highest=float(sample.max()))


def reconstruct(account, lookup, paths, market, times):
    """Sum signed level changes, independently of the parameter search cashflow tape."""
    nav = np.full(len(times), m.c.CAPITAL)
    fills = account["orders"]
    assert not account["insolvent"] and len(fills) == len({t["event"] for t in fills}) == account["trades"]
    for order in fills:
        k = order["event"]
        t = lookup[k]
        i, j = t["i"], t["last"]
        assert i == order["i"] and t["time"] == times[i]
        assert isclose(nav[i], order["equity"], abs_tol=1.e-6)
        assert isclose(order["units"]*t["risk"], order["risk"], abs_tol=1.e-7)
        if k not in paths:
            coeff = min(m.c.RISK, m.c.CAP*t["risk"]/t["price"])
            paths[k] = m.frozen.exact.limit.hull.signed(t, market, times)/coeff
        flow = paths[k]*order["risk"]
        assert isclose(float(flow[-1]), order["net"], abs_tol=1.e-6)
        nav[i:j+1] += flow
        nav[j+1:] += flow[-1]
    for field in m.src.FIELDS:
        total = fsum(v["risk"]*leg[field]*.5 for v in fills for leg in lookup[v["event"]]["legs"])
        assert isclose(total, account["components"][field], abs_tol=1.e-6)
    assert isclose(nav[-1], account["end"], abs_tol=1.e-6)
    dd, _, _ = m.c.drawdown(nav)
    assert isclose(dd, account["max_dd"], abs_tol=1.e-9)
    assert isclose(1-nav[account["low"]]/nav[account["high"]], dd, abs_tol=1.e-9)
    return nav


def analyze(name, account, items, proof, market, times, cache):
    a, z = m.chain.WINDOWS[name]
    assert times[288] == a and times[-1] == z and np.all(np.diff(times) == m.o.FIVE)
    nav = reconstruct(account, items, cache, market, times)
    i, j = map(int, times.searchsorted([LEFT, RIGHT]))
    u, v = (a, LEFT) if name == "primary" else (RIGHT, z)
    edge, common = split(times, nav, u, v), split(times, nav, LEFT, RIGHT)
    assert isclose(max(edge["carried_dd"], common["carried_dd"]), account["max_dd"], abs_tol=1.e-9)
    assert isclose(edge["change"]+common["change"], account["components"]["net"], abs_tol=1.e-6)
    baseline = {k: account[k] for k in ("end", "max_dd", "trades", "win", "components")}
    baseline.update(peak=times[account["high"]], trough=times[account["low"]])
    ids = [t["event"] for t in account["orders"]]
    assert all(proof[k]["payer"] for k in ids)
    events = sorted(k for k, t in proof.items() if LEFT < t["time"] <= RIGHT)
    funded = sorted(set(events) & set(ids))
    carries = {str(t): sorted(k for k in ids if items[k]["time"] <= t < times[items[k]["last"]])
               for t in (LEFT, RIGHT)}
    gates = crossings(times[288:], nav[288:])
    assert gates["terminal"] == previous.week.qualified(account)
    out = dict(common=common, edge=edge, baseline=baseline, gates=gates, events=events, funded=funded,
               carried_orders=carries, edge_entries=sum(u < items[k]["time"] <= v for k in ids))
    if name == "recent":
        out["day"] = split(times, nav, *cal.DAY)
        out["before_day"] = split(times, nav, a, cal.DAY[0])
        out["without_last_day"] = split(times, nav, a, z-DAY)
        out["days"] = [float(nav[k]) for k in range(j, len(times), 288)]
        assert len(out["days"]) == 18
    return out, nav[i:j+1]/nav[i]


def compare(left, right, before, after, clocks):
    """A shifted random entry may share a source ID without sharing a clock."""
    assert len(before) == len(after) == 166*288+1
    stats = attribution.compare(left, right)
    error = np.abs(before-after)
    stats.update(maximum_normalized_delta=float(error.max()), worst_time=LEFT+int(error.argmax())*m.o.FIVE,
                 same_marks=bool(np.allclose(before, after, rtol=1.e-10, atol=1.e-10)))
    x, y = clocks
    for label in ("events", "funded"):
        ids = set(left[label]) & set(right[label])
        matched = [k for k in ids if x[k]["time"] == y[k]["time"]]
        stats["overlap"][label].update(same_time=len(matched), same_quote=sum(x[k] == y[k] for k in matched))
    return stats


def main(root):
    target = root/"okx26-mac-v6-window-edges.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(previous.SECOND_FILE, previous.SECOND_SHA)
    v5 = m.p.archive(receipts.SOURCE, receipts.SHA)
    source = m.p.archive(quotes.SOURCE, quotes.SHA)
    scan = m.p.archive(previous.verify.FILE, previous.verify.DIGEST)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == doc[k] for doc in (old, v5, source, daily) for k in ("risk", "versions", "costs"))
    assert old["windows"] == v5["windows"] == source["windows"] == scan["windows"]
    assert old["locked"] == scan["locked"] == m.pick({n: scan["periods"][n] for n in m.EARLIER})
    keys = [V5, old["locked"], *old["hindsight"]]
    assert len(set(keys)) == 8 and set(keys[1:]) == set(scan["receipts"]["recent"])
    files = [Path(f) for f in (__file__, m.c.__file__, cal.__file__, attribution.__file__,
                               m.frozen.exact.limit.hull.__file__, m.policy.weeks.__file__)]
    result.update(inputs=list(dict.fromkeys([*old["inputs"], previous.SECOND_SHA, receipts.SHA, quotes.SHA,
                                              previous.verify.DIGEST, m.policy.weeks.SHA])),
                  sources={v.name: m.o.sha(v) for v in files}, windows={k: old["windows"][k] for k in m.LATER},
                  keys=keys, locked=old["locked"], hindsight=old["hindsight"], target=m.TARGET,
                  max_dd=m.src.MAX_DD, shared=[LEFT, RIGHT], comparison={})
    curves = {}
    for name in m.LATER:
        raw, _, broad, market, times = start(name)
        full = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
        output = result["periods"][name] = {}
        for label, tickets in m.chain.cc.groups(full["tickets"]):
            proof = source["periods"][name][label]["proof"]
            lookup = {r["event"]: r for r in tickets if r["event"] in proof}
            assert len(lookup) == len(proof)
            for k, t in lookup.items():
                q = proof[k]
                assert (t["symbol"], t["side"], t["time"], t["price"]) == (
                    q["symbol"], q["side"], q["time"], q["quote"])
            output[label], cache = {}, {}
            for key in keys:
                ref = (v5 if key == V5 else old)["periods"][name][label]
                account = ref[key]["base"] if key == V5 else ref["accounts"][key]["base"]
                original = scan["periods"][name][label][key]
                assert all(original[f] == account[f] for f in ("trades", "end", "max_dd", "components"))
                output[label][key], curves[name, label, key] = analyze(name, account, lookup, proof, market, times, cache)
        print(name, len(keys)*len(output), flush=True)
    for label in receipts.LABELS+("all",):
        summary = result["comparison"][label] = {}
        clocks = [source["periods"][n][label]["proof"] for n in m.LATER]
        for key in keys:
            left, right = [result["periods"][n][label][key] for n in m.LATER]
            summary[key] = compare(left, right, *(curves[n, label, key] for n in m.LATER), clocks)
            if label == "all":
                print(key, summary[key]["same_marks"], round(right["common"]["after"], 2), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

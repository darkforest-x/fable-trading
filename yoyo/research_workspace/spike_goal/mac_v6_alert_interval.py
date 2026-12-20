"""Explain pre-breach alerts on the unmodified Mac two-seat admission intervals.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_alert_interval <directory>
Never use the next admission, future peak or native payouts for a decision.
All attributions concern recorded paths only, not counterfactual vetoes.
"""
from math import fsum, isclose
from pathlib import Path
import sys

import numpy as np

from . import mac_v6_target_distance as previous

prior, m, history = previous.prior, previous.m, previous.history
edge = prior.edge
SOURCE = m.p.ROOT/"exp-spike-mac-v6-target-distance-okx26-20261220-v1"/"okx26-mac-v6-target-distance.json.gz"
SHA = "1cd40addee752bddd731d937f8fd8c362cf17747f4d521a755335144e7376753"


def intervals(nav, indices, failure):
    """Use (entry, next entry] and the carried high. Include the final expiry."""
    if not indices or indices != sorted(set(indices)) or indices[0] < 0 or indices[-1] >= len(nav)-1:
        raise ValueError("Expected ordered, distinct admissions before expiry")
    peaks = np.maximum.accumulate(nav)
    dd = 1.-nav/peaks
    hits = np.flatnonzero(dd >= prior.LIMIT)
    assert failure == (int(hits[0]) if len(hits) else None)
    peak_indices = np.maximum.accumulate(np.where(nav == peaks, np.arange(len(nav)), 0))
    for i, end in zip(indices, indices[1:]+[len(nav)-1]):
        if failure is not None and i >= failure:
            break
        worst = i+1+int(dd[i+1:end+1].argmax())
        high = int(peak_indices[worst])
        hit = failure is not None and failure <= end
        assert (dd[worst] >= prior.LIMIT) == hit
        yield i, end, worst, high, float(peaks[i]), hit


def movement(t, order, path, i, j):
    """Hold terminal signed P&L flat after release, exclude the entry charge at the left endpoint."""
    start, last = t["i"], t["last"]
    assert start == order["i"] <= i < last and len(path) == last-start+1 and i < j
    move = order["risk"]*(path[min(j, last)-start]-path[i-start])
    return dict(symbol=t["symbol"], side=t["side"], since=start, units=order["units"], net_change=move,
                order_net=order["net"], released=last <= j)


def reconcile(entry, original_high, equity, observed_high, predicted_high, remaining, incumbent, current, arrival):
    """Compare two decompositions of the same margin to the 50.1% line."""
    coeff = 1.-prior.LIMIT
    cash_delta = fsum([incumbent, current, -arrival])
    assert isclose(equity-entry, cash_delta, abs_tol=1.e-6)
    assert arrival >= 0 and observed_high >= original_high >= entry and predicted_high >= original_high-1.e-6
    margin = equity-coeff*observed_high
    initial = entry-coeff*original_high
    rise = coeff*(observed_high-original_high)
    assert isclose(initial+cash_delta-rise, margin, abs_tol=1.e-6)
    stress = remaining-coeff*predicted_high
    mark_diff = equity-remaining
    peak_diff = coeff*(predicted_high-observed_high)
    assert isclose(stress+mark_diff+peak_diff, margin, abs_tol=1.e-6)
    return dict(margin=margin, initial=initial, floor_increase=rise, incumbent=incumbent,
                new=current, arrival=arrival, projected_margin=stress, mark_gap=mark_diff, peak_gap=peak_diff)


def analyze(base, grid, lookup, market, cache, archived):
    nav = edge.reconstruct(base, lookup, cache, market, grid)
    rows, score = archived["rows"], archived["score"]
    orders = {o["event"]: o for o in base["orders"]}
    assert sorted(orders) == sorted(k for r in rows.values() for k in r["entries"])
    assert all(archived["base"][k] == base[k] for k in archived["base"])
    result, indices = {}, [int(i) for i in rows]
    for i, end, low, high, peak, hit in intervals(nav, indices, score["breach"]):
        q = rows[str(i)]
        assert hit == (i == score["event"]) and q["time"] == grid[i]
        assert isclose(q["current"], 1.-q["remaining"]/peak, abs_tol=1.e-8)
        assert isclose(q["peak"], max(peak, nav[i]+q["growth"]), abs_tol=1.e-6)
        active = {k for k, o in orders.items() if o["i"] <= i < lookup[k]["last"]}
        assert active == q["positions"].keys()
        detail = {k: movement(lookup[k], orders[k], cache[k], i, low) for k in sorted(active)}
        incumbent = fsum(v["net_change"] for k, v in detail.items() if k not in q["entries"])
        new = fsum(detail[k]["net_change"] for k in q["entries"])
        arrivals = rows[str(end)]["entries"] if low == end and str(end) in rows else []
        spent = fsum(orders[k]["units"]*lookup[k]["price"]*prior.EXIT for k in arrivals)
        parts = reconcile(nav[i], peak, nav[low], nav[high], q["peak"], q["remaining"], incumbent, new, spent)
        assert hit == (parts["margin"] <= 0) and q["alert"] == (parts["projected_margin"] <= 0)
        trade = {k: fsum(orders[key]["risk"]*leg[k]*.5 for key in q["entries"] for leg in lookup[key]["legs"])
                 for k in m.src.FIELDS}
        assert isclose(trade["net"], fsum(detail[key]["order_net"] for key in q["entries"]), abs_tol=1.e-6)
        result[str(i)] = dict(time=q["time"], end=int(grid[end]), high=int(grid[high]), worst=int(grid[low]),
                              peak=nav[high], trough=nav[low], equity=nav[i], prior_peak=peak, parts=parts,
                              drawdown=1.-nav[low]/nav[high], entries=q["entries"], arrivals=arrivals,
                              legs=detail, admission_pnl=trade, hit=hit, extra=q["extra"], alert=q["alert"])
    assert len(result) == score["opportunities"]
    for flag in ("alert", "extra"):
        cohort = [v for v in result.values() if v[flag]]
        assert len(cohort) == score[flag]["total"] and sum(v["hit"] for v in cohort) == score[flag]["hits"]
    return dict(base=archived["base"], intervals=result)


def main(root):
    target = root/"okx26-mac-v6-alert-interval.json.gz"
    if target.exists():
        raise FileExistsError(target)
    alerts = m.p.archive(SOURCE, SHA)
    first = m.p.archive(history.SOURCE, history.SHA)
    old = m.p.archive(edge.previous.SECOND_FILE, edge.previous.SECOND_SHA)
    v5 = m.p.archive(edge.receipts.SOURCE, edge.receipts.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == doc[k] for doc in (alerts, first, old, v5, daily) for k in ("versions", "risk", "costs"))
    assert alerts["windows"] == {**first["windows"], **old["windows"]} and old["windows"] == v5["windows"]
    assert alerts["max_dd"] == prior.LIMIT
    for path in map(Path, (prior.__file__, previous.__file__, edge.__file__, m.frozen.exact.limit.hull.__file__)):
        assert m.o.sha(path) == alerts["sources"][path.name]
    result.update({k: alerts[k] for k in ("windows", "target", "max_dd", "keys", "hindsight", "locked")})
    result.update(inputs=[*alerts["inputs"], SHA], sources={**alerts["sources"], Path(__file__).name: m.o.sha(Path(__file__))})
    for name in history.NAMES:
        if name == history.prior.NAME:
            _, (book, market, grid, _, _) = history.prior.source.earlier()
        else:
            raw, _, broad, market, grid = start(name)
            book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
        assert [grid[288], grid[-1]] == result["windows"][name] and np.all(np.diff(grid) == m.o.FIVE)
        groups = dict(m.chain.cc.groups(book["tickets"]))
        history.prior.early.paired(groups)
        output = result["periods"][name] = {}
        for label in history.CLOCKS:
            lookup = {t["event"]: t for t in groups[label]}
            assert len(lookup) == len(groups[label])
            cache, output[label] = {}, {}
            for key in alerts["keys"]:
                if name == history.prior.NAME:
                    baseline = first["accounts"][label][key]
                elif key == edge.V5:
                    baseline = v5["periods"][name][label][key]["base"]
                else:
                    baseline = old["periods"][name][label]["accounts"][key]["base"]
                ref = alerts["periods"][name][label][key]
                output[label][key] = analyze(baseline, grid, lookup, market, cache, ref)
        print(name, sum(len(r["intervals"]) for r in output["all"].values()), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

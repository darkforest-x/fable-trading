"""Read-only paired diagnostics for the sealed M3 timing experiment.

Run with ~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_m3_check FILE
Only existing independent native market receipts are read. Entries, not
account returns, are the unit. Cluster signal times by New York week.
"""
from collections import defaultdict
from pathlib import Path
import json
import sys

import numpy as np
import pandas as pd

from . import mac_v6_m3_entries as study

SHA = "d710a79e97dd8d221d866731bdc8b235f6b1de0b3df2610911e93a6dcc725fdb"


def interval(pairs):
    """Resample entire entry weeks, preserving all contemporaneous coins and controls."""
    if not pairs:
        return None
    times, values = zip(*pairs)
    week = pd.to_datetime(times, unit="ms", utc=True).tz_convert("America/New_York").isocalendar()
    clusters = defaultdict(list)
    for y, w, value in zip(week.year, week.week, values):
        clusters[int(y), int(w)].append(value)
    n = len(clusters)
    if n < 2:
        return None
    groups = [clusters[k] for k in sorted(clusters)]
    ix = np.random.default_rng(study.SEED).integers(0, n, size=(4999, n))
    means = np.array(list(map(sum, groups)))[ix].sum(axis=1) / np.array(list(map(len, groups)))[ix].sum(axis=1)
    return [n, *np.percentile(means, [2.5, 97.5]).tolist()]


def check(data):
    raw = data["events"]
    ledger = {(v["symbol"], v["side"], v["time"]):v for v in data["receipts"]}
    assert len(ledger) == len(data["receipts"])
    referenced = set()
    for r in raw:
        if not r["complete"]:
            assert r["time"] + study.DAY > data["windows"][r["period"]][1]
            continue
        for t in [r["time"], *r["controls"]]:
            key = r["symbol"], r["side"], t
            referenced.add(key)
            v = ledger[key]
            assert v["exit_time"] - v["time"] == study.DAY
            assert abs(v["gross"] - r["side"]*(v["exit_price"]/v["price"]-1)) < 1e-12
            assert abs(v["gross"] - v["net"] - v["fee"] - v["slip"] - v["funding"]) < 1e-12
    assert referenced == set(ledger)
    return ledger


def check_settlements(data, ledger):
    """Check sealed price bars and sum individual (entry, exit] settlement charges."""
    _, fees = study.inputs()
    checked = 0
    for symbol, info in data["instruments"].items():
        frame, digest = study.c.bars(symbol,info["start"],data["windows"]["recent"][1])
        assert digest == info["ohlc"]
        stamps = frame.index.as_unit("ms").asi8
        price = frame.close.to_numpy()
        tick, rate = map(np.array,zip(*fees[symbol]))
        for (coin,side,entry), record in ledger.items():
            if coin != symbol:
                continue
            end = record["exit_time"]
            include = (tick > entry) & (tick <= end)
            ix = stamps.searchsorted(tick[include])
            assert np.array_equal(stamps[ix], tick[include])
            cost = side * np.dot(price[ix],rate[include])/record["price"]
            assert abs(cost - record["funding"]) < 1e-12
            for t, px in ((entry,record["price"]), (end,record["exit_price"])):
                i = int(stamps.searchsorted(t))
                assert stamps[i] == t and abs(price[i]-px) < max(1e-14, px*1e-14)
            checked += 1
    assert checked == len(ledger)


def panel(rows, ledger):
    """Report entire arms and the retrospective common subset separately."""
    output = {}
    for name in study.STAGES:
        selected = [r for r in rows if r["stage"] == name]
        results = study.describe(selected, ledger)
        by_time = {(r["symbol"],r["side"],r["time"]):r for r in selected if r["complete"]}
        excess = []
        actual = []
        for k, r in by_time.items():
            v = ledger[k]["net"]
            actual.append((k[2], v))
            if len(r["controls"]) == 2:
                baseline = sum(ledger[k[0], k[1], t]["net"] for t in r["controls"])/2
                excess.append((k[2], v-baseline))
        results["mean_interval"] = interval(actual)
        results["paired_excess_interval"] = interval(excess)
        output[name] = results

    first = {(r["period"],r["event"]):r for r in rows if r["stage"]=="break"}
    joint = {}
    for r in rows:
        if r["stage"] == "pullback" and r["complete"]:
            b = first[r["period"],r["event"]]
            assert b["complete"] and b["time"] < r["time"]
            joint[r["symbol"],r["side"],b["time"],r["time"]] = (b,r)
    # A pullback seen later cannot select a real-time breakout.
    for j, name in enumerate(("joint_break","joint_pullback")):
        def get(row, t):
            return ledger[row["symbol"], row["side"], t]
        subset = [r[j] for r in joint.values()]
        matched = [r[j] for r in joint.values() if all(len(v["controls"]) == 2 for v in r)]
        output[name] = dict(all=study.stats([get(r,r["time"]) for r in subset]),
                            matched=study.stats([get(r,r["time"]) for r in matched]),
                            pooled_random=study.stats([get(r,t) for r in matched for t in r["controls"]]))
    return output


def compare(value, ref):
    # Python floats and the original NumPy scalar sums can differ by a few ulps.
    if isinstance(ref, dict):
        assert value.keys() == ref.keys()
        for k, v in ref.items():
            compare(value[k], v)
    elif isinstance(ref, list):
        assert len(value) == len(ref)
        for left, right in zip(value, ref):
            compare(left, right)
    elif isinstance(ref, float):
        assert abs(value-ref) < 1e-12
    else:
        assert value == ref


def main(path):
    data = study.p.archive(path,SHA)
    ledger = check(data)
    check_settlements(data,ledger)
    for name in ("consecutive", *data["windows"]):
        for arm in ("union", "structure", *study.ARMS):
            for side in (1,-1):
                part = [r for r in data["events"] if r["side"] == side
                        and (name == r["period"] or (name == "consecutive" and r["period"] != "recent"))
                        and (arm in ("union", r["arm"]) or (arm == "structure" and r["arm"] != "V3"))]
                result = panel(part, ledger)
                if name != "consecutive" and arm != "structure":
                    for stage in study.STAGES:
                        ref = data["summary"][f"{name}/{arm}/{side}/{stage}"]
                        compare({k:result[stage][k] for k in ref}, ref)
                print(json.dumps([name,arm,side,result], allow_nan=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

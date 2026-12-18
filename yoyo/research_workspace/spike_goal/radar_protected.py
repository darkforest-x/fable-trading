"""Protected price-room diagnostic for the native Mac radar feeds, not entry or exit signals.

.venv/bin/python -m yoyo.research_workspace.spike_goal.radar_protected <directory>
Use the existing two-slot product relaxation. Split only where no observation's favorable
excursion can extend past the next start. An entry at that close cannot earn that bar.
"""
import math
import sys
from pathlib import Path

import numpy as np

from . import capital as c
from . import confirmation as m
from . import confirmation_capital as cc
from . import expanded as e
from . import observe as o
from . import peers as p
from . import protected
from . import radar_capital as cap
from . import resonance as r
from . import room

BOTH = p.ROOT / "exp-spike-radar-confirmation-okx26-20261219-v1/okx26-confirmation-capital.json.gz"
SHA = "51b608987ce403ae9cdc7a90aab7e49dbccd81d95fd3c5f0cca8d30a95218e35"


def partitions(items):
    block, end = [], None
    for item in sorted(items, key=lambda r: (r["i"], r["key"])):
        if block and item["i"] >= end:
            yield block
            block = []
        if not block:
            end = item["i"]
        end = max(end, item["i"] + len(item["factors"]))
        block.append(item)
    if block:
        yield block


def ceiling(items):
    parts = [room.evaluate(group) for group in partitions(items)]
    return dict(count=len(items), two_slot=math.prod(b["two_slot"] for b in parts),
                unlimited=math.prod(b["unlimited"] for b in parts), blocks=len(parts))


def label(t, data, rates, offset):
    i, last = t["i"] - offset, t["end_i"] - offset
    assert t["price"] == data[i, 3]
    loose = room.room(data, rates, i, last, t["side"])
    path, share, hit = protected.truncate(loose, data, i, t["side"], t["stop"])
    actual = 1 + share*c.CAP*t["risk"]/t["price"]*t["net_r"]
    assert t["last"] <= t["i"] + len(path)
    assert path[-1] >= actual - 1e-10
    return dict(i=t["i"], key=t["event"], draw=t["draw"], matches=t["matches"], stop_touch=hit,
                cut=t["i"] + len(path), factors=path, generous_factor=float(path[-1]),
                actual_factor=actual, share=share)


def period(name, old, new, fees, *, make_label=label):
    start, end = o.PERIODS[name]
    tickets = old["tickets"] + new["tickets"]
    info = {**old["instruments"], **new["instruments"]}
    labels = []
    for symbol, meta in info.items():
        left = meta["start"]
        frame, digest = c.bars(symbol, left, end)
        assert digest == meta["ohlc_sha256"]
        data = frame.to_numpy()
        offset = (left-start) // o.FIVE
        rates = e.rates_for(fees[symbol]["ticks"], np.arange(left-288*o.FIVE, end+o.FIVE, o.FIVE))
        labels.extend(make_label(t, data, rates, offset) for t in tickets if t["symbol"] == symbol)
    assert len(labels) == len(tickets)
    accounts = {**old["accounts"], **new["accounts"]}
    outputs = {}
    for arm in (*cap.ARMS, m.BOTH, "union"):
        subset = [x for x in labels if arm == "union" or x["key"].startswith(arm+"/")]
        bounds = {}
        for group, items in cc.groups(subset):
            v = ceiling(items)
            if arm != "union":
                actual = accounts[arm][group]
                assert actual["candidates"] == v["count"] and c.CAPITAL * v["two_slot"] >= actual["end"]
                v.update(actual=actual["end"], fixed_ceiling=actual["subset_ceiling"])
            else:
                assert all(v["two_slot"] + 1e-6 >= prev[group]["two_slot"] for prev in outputs.values())
                v["fixed_ceiling"] = new["union_ceiling"][group]
            bounds[group] = v
        outputs[arm] = bounds
        print(name, arm, {k:(v["count"], v["two_slot"], v["unlimited"]) for k,v in bounds.items()}, flush=True)
    return dict(bounds=outputs, evidence=[{k:v for k,v in t.items() if k != "factors"} for t in labels])


def main(path):
    out = path / "okx26-radar-protected.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(m.BASE / "okx26-radar-capital.json.gz", m.PREVIOUS)
    new = p.archive(BOTH, SHA)
    assert old["risk"] == new["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP]
    fees = {**c.read(p.BASE, "funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    result = dict(sources=[m.PREVIOUS, SHA, c.FILES["funding"], e.FUNDING_HASH],
                  risk=old["risk"], periods={})
    for name in ("primary", "preceding"):
        result["periods"][name] = period(name, old["periods"][name], new["periods"][name], fees)
    packed = c.pack(result)
    with out.open("xb") as stream:
        stream.write(packed)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

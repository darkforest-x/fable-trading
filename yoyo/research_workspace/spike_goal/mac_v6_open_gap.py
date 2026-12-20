"""Measure the gap after the delayed simulated entry quote without rebooking a trade.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_open_gap <directory>
The next open and range are diagnostic labels only. An observed trade cannot
establish available depth, queue priority, latency, mark or margin eligibility.
"""
from decimal import Decimal
from math import fsum, isclose
from pathlib import Path
import sys

import numpy as np

from . import mac_v6_native_prefix as native

m, ref = native.m, native.cap
verify = ref.cover.verify
PREFIX = m.p.ROOT/"exp-spike-mac-v6-native-prefix-okx26-20261220-v1"/"okx26-mac-v6-native-prefix.json.gz"
DIGEST = "f1da9d8dc594d9faf85a2cc37d78836fdd2aabe97dbc91bc08c64facd50172a3"


def gap(side, quote, opening, low, high):
    """Compare a buyer to the low, a seller to the high, strictly beyond signed entry friction."""
    if side not in (-1, 1) or not (0 < low <= opening <= high and quote > 0):
        raise ValueError("Invalid contract direction, quote or OHLC range")
    if not np.isfinite([quote, opening, low, high]).all():
        raise ValueError("Non-finite OHLC or quote")
    price, op, best = map(lambda v: Decimal(str(v)), [quote, opening, low if side == 1 else high])
    slip = Decimal(str(m.c.SLIP))
    change, favorable = side*(op-price), side*(best-price)
    assert favorable <= change
    return dict(open_bps=float(change*10000/price), best_bps=float(favorable*10000/price),
                outside=change > price*slip, entire_bar=favorable > price*slip)


def read_ranges(market, grid, expected):
    """Use exactly the historical OKX M5 files checked in the existing extreme stress audit."""
    frames = {}
    assert expected.keys() == market.keys()
    for symbol, (price, _) in market.items():
        first = int(np.flatnonzero(np.isfinite(price))[0])
        frame, digest = m.c.bars(symbol, int(grid[first])+288*m.o.FIVE, int(grid[-1]))
        assert expected[symbol] == digest
        assert np.array_equal(frame.index.as_unit("ms").asi8, grid[first:])
        assert np.array_equal(frame.close.values, price[first:])
        frames[symbol] = first, frame[["open", "low", "high", "close"]].to_numpy()
    return frames


def observed(t, frames, grid):
    """Quote index i is the closing timestamp. The next market bar opens at that timestamp."""
    s, i, at = t["symbol"], t["i"], t["time"]
    first, bars = frames[s]
    j = i-first
    assert 0 <= j < len(bars)-1 and at == grid[i] and grid[i+1] == at+m.o.FIVE
    quote = bars[j, 3]
    assert quote == t["price"]
    opening, low, high, _ = bars[j+1]
    return dict(symbol=s, model=t["model"], side=t["side"], time=at, i=i, quote=quote,
                opening=opening, low=low, high=high, **gap(t["side"], quote, opening, low, high))


def summarize(records):
    assert records
    worst = max(records, key=lambda k: records[k]["open_bps"])
    return dict(n=len(records), outside=sum(v["outside"] for v in records.values()),
                entire_bar=sum(v["entire_bar"] for v in records.values()), worst=worst,
                maximum=records[worst]["open_bps"],
                median=float(np.median([v["open_bps"] for v in records.values()])))


def weight(records, receipts):
    """Count each entry once. Do not treat the two exit legs as new entry orders."""
    amounts = {v["event"]: v["units"]*records[v["event"]]["quote"] for v in receipts}
    assert len(amounts) == len(receipts) and all(v > 0 for v in amounts.values())
    assert all(v["i"] == records[v["event"]]["i"] for v in receipts)
    turnover = fsum(amounts.values())
    affected = fsum(v for k, v in amounts.items() if records[k]["outside"])
    return dict(turnover=turnover, outside=affected, fraction=affected/turnover,
                worst=max(amounts, key=amounts.get), maximum=max(amounts.values()))


def compare(items, timeline, grid, frames, prefix=None):
    quotes = {t["event"]: t for t in timeline["events"] if t["kind"]}
    rows = {t["event"]: observed(t, frames, grid) for t in items if t["event"] in quotes}
    assert rows.keys() == quotes.keys()
    for key, r in rows.items():
        assert r["symbol"] == quotes[key]["symbol"] and r["i"] == quotes[key]["time"]
        if prefix is not None:
            checked = prefix[key]
            assert r["time"] == checked["quote"] and r["quote"] == checked["price"]
            assert all(r[k] == checked["row"][k] for k in ("symbol", "model", "side"))
    baseline = timeline["base"]
    orders = baseline["orders"]
    funded = {o["event"]: rows[o["event"]] for o in orders}
    assert len(funded) == len(orders)
    sizes = weight(rows, orders)
    assert isclose(sizes["turnover"], baseline["turnover"], rel_tol=1e-10)
    return dict(records=rows, funded=list(funded), all_quotes=summarize(rows),
                funded_quotes=summarize(funded), notional=sizes)


def main(root):
    out = root/"okx26-mac-v6-open-gap.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prefix = m.p.archive(PREFIX, DIGEST)
    old = m.p.archive(ref.REFERENCE, ref.DIGEST)
    scan = m.p.archive(verify.FILE, verify.DIGEST)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert not prefix["failures"] and prefix["window"] == old["windows"]["recent"]
    assert all(result[k] == old[k] == scan[k] for k in ("versions", "costs"))
    assert old["risk"] == result["risk"] == scan["reference_risk"] and result["costs"][-1] == m.c.SLIP
    assert old["locked"] == scan["locked"] and old["windows"] == scan["windows"]
    for path in map(Path, [m.__file__, m.c.__file__, m.src.__file__]):
        assert old["sources"][path.name] == m.o.sha(path)
    result.update(inputs=[*old["inputs"], ref.DIGEST, verify.DIGEST, DIGEST], windows=old["windows"],
                  sources={**old["sources"], Path(__file__).name: m.o.sha(Path(__file__))},
                  stress_bars=old["stress_bars"], locked=old["locked"], periods={})
    for name in m.EARLIER+m.LATER:
        raw, _, broad, market, grid = start(name)
        book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
        frames = read_ranges(market, grid, old["stress_bars"][name])
        output = result["periods"][name] = {}
        for label, items in m.chain.cc.groups(book["tickets"]):
            earlier = prefix["proof"] if name == "recent" and label == "all" else None
            output[label] = compare(items, old["periods"][name][label], grid, frames, earlier)
        assert output["random1"]["records"].keys() == output["random2"]["records"].keys() == (
            output["matched"]["records"].keys()) <= output["all"]["records"].keys()
        print(name, [(v["funded_quotes"]["outside"], v["funded_quotes"]["n"],
                      v["funded_quotes"]["entire_bar"]) for v in output.values()], flush=True)
    recent = result["periods"]["recent"]["all"]
    assert prefix["funded"] == recent["funded"]
    result["recent_sizes"] = {}
    for k, orders in scan["receipts"]["recent"].items():
        assert [t["event"] for t in orders] == recent["funded"]
        amount = weight(recent["records"], orders)
        assert isclose(amount["turnover"], scan["periods"]["recent"]["all"][k]["turnover"], rel_tol=1e-10)
        result["recent_sizes"][k] = amount
    with out.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

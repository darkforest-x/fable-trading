"""Classify evidence for resting targets in the original Mac funded accounts.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_maker_touch <directory>
Use only archived native fills, actual fee components and matching OKX bar
extremes. Do not infer queue position, change exits, or calculate new returns.
"""
from collections import Counter
from decimal import Decimal
from math import fsum, isclose, isfinite
from pathlib import Path
import sys

from . import mac_v6_quote_spacing as prior

m, gap, cover = prior.m, prior.gap, prior.cover
SOURCE = m.p.ROOT/"exp-spike-mac-v6-delay-price-okx26-20261220-v1"/"okx26-mac-v6-delay-price.json.gz"
SHA = "4073a325aa04ab1101c0460bec380a818d1823984310a89f0c9283e206b470f3"


def classify(side, target, fill, opening, low, high):
    """Measure the signed extreme against the posted limit, not the reported fill."""
    if side not in (-1, 1) or not all(isfinite(v) and v > 0 for v in (target, fill, opening, low, high)):
        raise ValueError("Need signed direction and positive finite prices")
    if not low <= opening <= high:
        raise ValueError("Inconsistent opening print")
    level, price, op, extreme = (Decimal(str(v)) for v in (target, fill, opening, high if side == 1 else low))
    distance = side*(extreme-level)
    return dict(classification="through" if distance > 0 else "touch" if distance == 0 else "miss",
                bps=float(distance*10000/level), opening_through=side*(op-level) > 0,
                fill_at_limit=price == level, worse=side*(price-level) < 0,
                fill_inside=bool(low <= fill <= high))


def inspect(ticket, frames, grid):
    """Join each resting leg by native ID and exit index, after the actual entry close."""
    i, s, side = ticket["i"], ticket["symbol"], ticket["side"]
    first, prices = frames[s]
    assert first <= i < len(grid) and ticket["time"] == grid[i] and ticket["price"] == prices[i-first, 3]
    legs = sorted(ticket["legs"], key=lambda v: v["key"].rsplit("/", 1)[-1])
    assert [leg["key"].rsplit("/", 1)[1] for leg in legs] == ["0", "1"]
    assert legs[0]["key"].rsplit("/", 1)[0] == legs[1]["key"].rsplit("/", 1)[0]
    assert len(ticket["targets"]) == 2
    details = []
    for part, (target, leg) in enumerate(zip(ticket["targets"], legs)):
        j, fill = leg["j"], leg["exit_price"]
        assert i < j < len(grid) and grid[j-1] <= leg["exit_time"] <= grid[j]
        maker = leg["reason"] == 4
        fee = ticket["price"]*m.c.TAKER + fill*(m.c.MAKER if maker else m.c.TAKER)
        assert abs(fee/ticket["risk"]-leg["fees"]) < 1.e-5
        slip = (ticket["price"]+(0. if maker else fill))*m.c.SLIP
        assert isclose(leg["friction"], slip/ticket["risk"], abs_tol=1.e-7)
        info = dict(part=part, reason=leg["reason"], j=j, fill=fill, time=int(grid[j]),
                    exit_time=leg["exit_time"], maker=maker, target=target)
        if maker:
            assert target and side*(target-ticket["price"]) > 0
            opening, low, high, _ = map(float, prices[j-first])
            info.update(opening=opening, low=low, high=high,
                        **classify(side, target, fill, opening, low, high))
        details.append(info)
    return dict(symbol=s, side=side, i=i, entry=ticket["price"], legs=details)


def exposure(ledger, lookup, records):
    """Measure recorded turnover, including each entry once and each exit at half size."""
    assert not ledger["insolvent"] and len(ledger["orders"]) == ledger["trades"]
    totals = {k: [] for k in m.src.FIELDS}
    entry, exits, maker, fees = [], [], [], []
    events, reasons = set(), Counter()
    for order in ledger["orders"]:
        event = order["event"]
        assert event not in events
        events.add(event)
        t, receipt = lookup[event], records[event]
        assert order["i"] == receipt["i"] and isclose(order["units"]*t["risk"], order["risk"])
        entry.append(order["units"]*receipt["entry"])
        half = order["units"]*.5
        for leg in receipt["legs"]:
            amount = half*leg["fill"]
            exits.append(amount)
            reasons[str(leg["reason"])] += 1
            fees.append(amount*(m.c.MAKER if leg["maker"] else m.c.TAKER))
            if leg["maker"]:
                maker.append((event, leg, amount))
        for field in totals:
            totals[field].extend(v[field]*order["risk"]*.5 for v in t["legs"])
        assert isclose(t["net_r"]*order["risk"], order["net"], abs_tol=1.e-7)
    assert isclose(fsum(entry), ledger["turnover"], rel_tol=1.e-10)
    assert len(exits) == len(entry)*2
    for field, parts in totals.items():
        assert isclose(fsum(parts), ledger["components"][field], abs_tol=1.e-6)
    assert isclose(fsum(entry)*m.c.TAKER+fsum(fees), fsum(totals["fees"]), abs_tol=1.e-5)
    groups = {}
    for name in ("through", "touch", "miss"):
        chosen = [(k, leg, amount) for k, leg, amount in maker if leg["classification"] == name]
        groups[name] = dict(n=len(chosen), parents=len({k for k, _, _ in chosen}),
                            first=sum(leg["part"] == 0 for _, leg, _ in chosen),
                            amount=fsum(a for _, _, a in chosen))
    assert sum(x["n"] for x in groups.values()) == len(maker)
    return dict(events=[o["event"] for o in ledger["orders"]], trades=len(events), reasons=dict(reasons),
                entry=fsum(entry), exits=fsum(exits), maker_n=len(maker), maker_amount=fsum(v for _, _, v in maker),
                maker_fee=fsum(v for _, _, v in maker)*m.c.MAKER, groups=groups,
                opening_through=sum(t["opening_through"] for _, t, _ in maker),
                outside=sum(not t["fill_inside"] for _, t, _ in maker),
                off_limit=sum(not t["fill_at_limit"] for _, t, _ in maker),
                worse=sum(t["worse"] for _, t, _ in maker))


def main(root):
    target = root/"okx26-mac-v6-maker-touch.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(SOURCE, SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert m.policy.weeks.SHA in old["inputs"] and tuple(old["keys"]) == cover.KEYS
    assert old["costs"] == [m.c.MAKER, m.c.TAKER, m.c.SLIP]
    assert all(result[k] == old[k] for k in ("risk", "versions", "costs"))
    assert {k: tuple(v) for k, v in old["windows"].items()} == m.chain.WINDOWS
    for path in map(Path, [m.c.__file__, gap.__file__, m.__file__, prior.__file__]):
        assert old["sources"][path.name] == m.o.sha(path)
    result.update(sources={**old["sources"], Path(__file__).name: m.o.sha(Path(__file__))},
                  inputs=[*old["inputs"], SHA], windows=old["windows"], keys=cover.KEYS,
                  locked=old["locked"], stress_bars=old["stress_bars"], periods={})
    for name in m.EARLIER+m.LATER:
        raw, _, broad, market, grid = start(name)
        frames = gap.read_ranges(market, grid, old["stress_bars"][name])
        book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
        output = result["periods"][name] = {}
        for label, items in m.chain.cc.groups(book["tickets"]):
            lookup = {t["event"]: t for t in items}
            assert len(lookup) == len(items)
            accounts = old["periods"][name][label]["accounts"]
            ledgers = {k: accounts[k]["base"] for k in cover.KEYS}
            funded = {r["event"] for ledger in ledgers.values() for r in ledger["orders"]}
            records = {k: inspect(lookup[k], frames, grid) for k in sorted(funded)}
            stats = {k: exposure(a, lookup, records) for k, a in ledgers.items()}
            output[label] = dict(records=records, accounts=stats)
        print(name, [s["accounts"][old["locked"]]["groups"]["touch"]["n"] for s in output.values()], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

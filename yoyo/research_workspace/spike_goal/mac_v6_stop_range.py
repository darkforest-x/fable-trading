"""Audit archived market exits without changing any order, cost or return.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_stop_range <directory>
All range observations are ex-post labels on already funded native half legs.
"""
from decimal import Decimal
from math import fsum, isclose, isfinite, ulp
from pathlib import Path
import sys

from . import mac_v6_maker_touch as prior

m = prior.m
SOURCE = m.p.ROOT/"exp-spike-mac-v6-maker-touch-okx26-20261220-v1"/"okx26-mac-v6-maker-touch.json.gz"
SHA = "9464d52b767032c59a28ce090a5f6004c865bc797cbce336c74ce0e571ed68e9"


def evidence(side, fill, bar, initial=None):
    """Compare a long exit to the high, and a short exit to the low, at the same M5 index."""
    opening, low, high, close = map(float, bar)
    if side not in (-1, 1) or not all(isfinite(x) and x > 0 for x in (*bar, fill)):
        raise ValueError("Invalid side or trade price")
    if not (low <= opening <= high and low <= close <= high):
        raise ValueError("Invalid open or close")
    price, op, best = map(lambda v: Decimal(str(v)), [fill, opening, high if side == 1 else low])
    limit = Decimal(str(m.c.SLIP))
    lack = side*(price-best)
    edge = min(max(fill, low), high)
    data = dict(opening=opening, low=low, high=high, close=close,
                inside=low <= fill <= high, edge_ulps=abs(fill-edge)/ulp(fill),
                better_than_range=lack > 0, beyond_slip=lack > limit*price,
                best_gap_bps=float(10000*lack/price))
    if initial is not None:
        if not isfinite(initial) or initial <= 0:
            raise ValueError("Invalid initial stop")
        trigger = Decimal(str(initial))
        reached = low <= initial if side == 1 else high >= initial
        distance = side*(trigger-op)
        data.update(stop=initial, reached=reached, gap=distance > 0,
                    gap_bps=float(10000*distance/trigger), gap_over_slip=distance > trigger*limit,
                    at_open=fill == opening, at_stop=fill == initial,
                    open_worse_than_fill_budget=side*(price-op) > price*limit)
    return data


def inspect(ticket, frames, grid, archived):
    """Verify the archived IDs, costs and bar alignment before reading ex-post exit evidence."""
    assert prior.inspect(ticket, frames, grid) == archived
    first, bars = frames[ticket["symbol"]]
    original, runner = archived["legs"]
    rows = []
    for leg in (original, runner):
        reason, j = leg["reason"], leg["j"]
        if reason == 4:
            continue
        if reason not in (0, 1, 5):
            raise ValueError("Unknown market exit type")
        assert first < j and ticket["i"] < j <= ticket["end_i"]
        info = evidence(ticket["side"], leg["fill"], bars[j-first], ticket["stop"] if reason == 1 else None)
        if reason == 0:
            assert j == ticket["end_i"]
            info.update(close_ulps=abs(leg["fill"]-info["close"])/ulp(info["close"]))
        if reason == 5:
            assert leg["part"] == 1 and original["maker"] and original["j"] <= j
            info.update(first_target_j=original["j"], same_bar=original["j"] == j)
        rows.append(dict(leg, **info))
    return dict(symbol=ticket["symbol"], side=ticket["side"], legs=rows)


def summarize(ledger, records, reference):
    """Count affected parents once and turnover by the native half-quantity on each exit."""
    orders = ledger["orders"]
    assert [r["event"] for r in orders] == reference["events"]
    rows = [(r["event"], leg, r["units"]*.5*leg["fill"]) for r in orders
            for leg in records[r["event"]]["legs"]]
    total = fsum(amount for _, _, amount in rows)
    assert len(rows)+reference["maker_n"] == 2*len(orders)
    assert isclose(total+reference["maker_amount"], reference["exits"], rel_tol=1.e-12)
    assert isclose((total+reference["entry"])*m.c.SLIP, ledger["components"]["friction"], abs_tol=1.e-6)
    assert isclose((total+reference["entry"])*m.c.TAKER+reference["maker_fee"],
                   ledger["components"]["fees"], abs_tol=1.e-5)

    def stats(sample):
        return dict(legs=len(sample), parents=len({k for k, _, _ in sample}),
                    amount=fsum(a for _, _, a in sample))

    initial, protected, expiry = ([r for r in rows if r[1]["reason"] == reason] for reason in (1, 5, 0))
    stops = initial+protected
    return dict(initial=stats(initial), protected=stats(protected), expiry=stats(expiry),
                not_reached=stats([r for r in initial if not r[1]["reached"]]),
                gap=stats([r for r in initial if r[1]["gap"]]),
                large_gap=stats([r for r in initial if r[1]["gap_over_slip"]]),
                gap_uncovered=stats([r for r in initial if r[1]["gap"] and r[1]["open_worse_than_fill_budget"]]),
                same_bar=stats([r for r in protected if r[1]["same_bar"]]),
                outside=stats([r for r in stops if not r[1]["inside"]]),
                better=stats([r for r in stops if r[1]["better_than_range"]]),
                beyond_slip=stats([r for r in stops if r[1]["beyond_slip"]]),
                off_close=stats([r for r in expiry if r[1]["close_ulps"] > 0]),
                off_close_over_ulp=stats([r for r in expiry if r[1]["close_ulps"] > 1]))


def main(root):
    target = root/"okx26-mac-v6-stop-range.json.gz"
    if target.exists():
        raise FileExistsError(target)
    ref = m.p.archive(SOURCE, SHA)
    old = m.p.archive(prior.SOURCE, prior.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert prior.SHA in ref["inputs"] and m.policy.weeks.SHA in old["inputs"]
    assert tuple(ref["keys"]) == prior.cover.KEYS and ref["costs"] == [m.c.MAKER, m.c.TAKER, m.c.SLIP]
    assert all(result[k] == ref[k] == old[k] for k in ("risk", "versions", "costs"))
    assert {k: tuple(v) for k, v in ref["windows"].items()} == m.chain.WINDOWS
    for path in map(Path, [prior.__file__, m.c.__file__, prior.gap.__file__, m.__file__]):
        assert ref["sources"][path.name] == m.o.sha(path)
    result.update(sources={**ref["sources"], Path(__file__).name: m.o.sha(Path(__file__))},
                  inputs=[*ref["inputs"], SHA], windows=ref["windows"], keys=ref["keys"],
                  locked=ref["locked"], stress_bars=ref["stress_bars"], periods={})
    for name in m.EARLIER+m.LATER:
        raw, _, broad, market, grid = start(name)
        frames = prior.gap.read_ranges(market, grid, ref["stress_bars"][name])
        book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
        output = result["periods"][name] = {}
        for label, items in m.chain.cc.groups(book["tickets"]):
            quotes = {t["event"]: t for t in items}
            assert len(quotes) == len(items)
            checked = ref["periods"][name][label]
            receipts = checked["records"]
            accounts = old["periods"][name][label]["accounts"]
            records = {k: inspect(quotes[k], frames, grid, rec) for k, rec in receipts.items()}
            stats = {}
            for k in ref["keys"]:
                ledger = accounts[k]["base"]
                assert prior.exposure(ledger, quotes, receipts) == checked["accounts"][k]
                stats[k] = summarize(ledger, records, checked["accounts"][k])
            output[label] = dict(records=records, accounts=stats)
        assert tuple(output) == prior.cover.CLOCKS
        print(name, [v["accounts"][ref["locked"]]["beyond_slip"]["legs"] for v in output.values()], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

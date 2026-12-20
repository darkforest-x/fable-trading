"""Check unrecorded sibling price-order possibilities on the signed Mac books.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_runner_order <directory>
This is an ex-post support check, not a new intrabar policy or a replay.
"""
from collections import Counter
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from math import fsum, isclose, ulp
from pathlib import Path
import sys

from . import mac_v6_minute_order as minute

prior = minute.prior
m, maker = prior.m, prior.maker


def protection(symbol, entry, side):
    """Return the research grid and the fee-only level, not an exchange tick estimate."""
    if side not in (-1, 1) or not entry > 0:
        raise ValueError("Invalid side or entry")
    tick = Decimal("1e-10") if symbol == "PEPE-USDT-SWAP" else Decimal("1e-7")
    signed = side*Decimal(str(m.c.TAKER))
    fee = Decimal(str(entry))*(1+signed)/(1-signed)
    level = fee.quantize(tick, rounding=ROUND_CEILING if side == 1 else ROUND_FLOOR)
    return float(tick), float(level)


def classify(side, first, second, stop, level, tick, bar, outcome):
    """Require a feasible strict excursion after TP1 and before TP2 or the close.

    Never count a tie, a deferred activation, an old-stop touch, or a gap at
    the open as evidence of this specific ordering. Keep the conditions in
    the original price units with a one-tick cushion on computed levels.
    """
    flags = prior.constraints(side, stop, first, second, level, bar, True)
    worst = bar[1] if side == 1 else bar[2]
    distinct = second is None or side*(second-first) > max(ulp(first), ulp(second))
    flags.update(distinct=distinct, active=side*(first-level) > 2*tick,
                 clear_cross=side*(level-worst) > tick,
                 close_margin=side*(bar[3]-level) > tick)
    if outcome not in ("second", "held", "expiry", "original", "protected"):
        raise ValueError("Unknown runner outcome")
    if outcome == "protected":
        return "recorded", flags
    if not distinct:
        return "equal", flags
    if not flags["active"]:
        return "activation_uncertain", flags
    if not flags["original_clear"] or outcome == "original":
        return "initial_overlap", flags
    if not (flags["open_before_target"] and flags["first_reached"]):
        return "open_or_boundary", flags
    if not flags["clear_cross"]:
        return "no_strict_cross", flags
    if outcome == "second":
        assert not flags["second_clear"] and second is not None
        return "possible", flags
    if not (flags["close_margin"] and flags["second_clear"]):
        return "other_overlap", flags
    return "possible", flags


def inspect(t, receipt, close, alt, recorded):
    """Use actual native leg IDs, targets, timestamps and the verified TP1 envelope."""
    a, b = sorted(t["legs"], key=lambda v: v["key"].rsplit("/", 1)[1])
    assert a["key"][:-1] == b["key"][:-1] and a["key"].endswith("/0") and b["key"].endswith("/1")
    assert a["j"] <= b["j"] == t["last"] <= t["end_i"]
    for leg, rec in zip((a, b), receipt["legs"]):
        assert (leg["reason"], leg["j"], leg["exit_price"]) == (rec["reason"], rec["j"], rec["fill"])
    assert receipt["entry"] == t["price"] and receipt["symbol"] == t["symbol"] and receipt["side"] == t["side"]
    if a["reason"] != 4:
        assert recorded is None and b["reason"] not in (4, 5)
        return None
    outcome = "held" if b["j"] > a["j"] else {0: "expiry", 1: "original", 4: "second", 5: "protected"}[b["reason"]]
    initial = receipt["legs"][0]
    bar = [initial[k] for k in ("opening", "low", "high")]+[float(close[a["j"]])]
    first, second = t["targets"]
    assert first == initial["target"] and second == receipt["legs"][1]["target"]
    tick, level = protection(t["symbol"], t["price"], t["side"])
    assert (outcome == "protected") == (recorded is not None)
    if recorded is not None:
        assert recorded["bar"] == bar and recorded["time"] == initial["time"]
        assert abs(recorded["protected_fill"]-level) <= tick+2*ulp(level)
    kind, flags = classify(t["side"], first, second, t["stop"], level, tick, bar, outcome)
    return dict(symbol=t["symbol"], side=t["side"], time=initial["time"], bar=bar,
                entry=t["price"], targets=t["targets"], stop=t["stop"], level=level, tick=tick,
                outcome=outcome, reason=b["reason"], outcome_time=b["exit_time"],
                flags=flags, classification=kind, ambiguous=[a["ambiguous"], b["ambiguous"]],
                alternative=m.chain.cap.key(t) in alt, runner_fill=b["exit_price"])


def positions(ledger, records, old):
    """Count funded parents and actual original half-quantity turnover. No assumed loss."""
    orders = {r["event"]: r for r in ledger["orders"]}
    assert len(orders) == ledger["trades"] and not ledger["insolvent"]
    cases = {k: r for k, r in records.items() if k in orders}
    recorded = {k: orders[k]["units"]*.5*r["runner_fill"] for k, r in cases.items()
                if r["classification"] == "recorded"}
    assert recorded == old["amounts"]
    review = {k: orders[k]["units"]*.5*r["runner_fill"] for k, r in cases.items()
              if r["classification"] == "possible"}
    assert all(x > 0 for x in review.values())
    assert isclose(fsum(r["net"] for r in orders.values()), ledger["components"]["net"], abs_tol=1.e-6)
    return dict(parents=len(orders), first=len(cases), previous=len(recorded), amounts=review,
                nominal=fsum(review.values()), alternative=sum(cases[k]["alternative"] for k in review),
                types=dict(Counter(cases[k]["outcome"] for k in review)))


def main(root):
    target = root/"okx26-mac-v6-runner-order.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(minute.SOURCE, minute.SHA)
    touch = m.p.archive(prior.prior.SOURCE, prior.prior.SHA)
    accounts = m.p.archive(maker.SOURCE, maker.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(h in old["inputs"] for h in (prior.prior.SHA, maker.SHA, m.policy.weeks.SHA))
    for doc in (old, touch, accounts):
        assert all(result[k] == doc[k] for k in ("versions", "risk", "costs"))
        assert doc["windows"] == old["windows"] and doc["keys"] == old["keys"]
    sources = dict(old["sources"])
    for path in map(Path, [__file__, prior.__file__, minute.__file__, m.chain.cap.__file__, m.c.__file__,
                           m.o.ROOT/"yoyo/layers/l3_backtest/nautilus_independent.py"]):
        assert sources.setdefault(path.name, m.o.sha(path)) == m.o.sha(path)
    result.update(sources=sources, inputs=[*old["inputs"], minute.SHA], windows=old["windows"],
                  locked=old["locked"], keys=old["keys"], periods={})
    for n in m.EARLIER+m.LATER:
        raw, _, broad, market, grid = start(n)
        book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
        alt = {m.chain.cap.key(t) for t in book["alternative"]}
        output = result["periods"][n] = {}
        for label, items in m.chain.cc.groups(book["tickets"]):
            tickets = {t["event"]: t for t in items}
            assert len(tickets) == len(items)
            previous = old["periods"][n][label]
            receipts = touch["periods"][n][label]["records"]
            records = {}
            for k, receipt in receipts.items():
                t = tickets[k]
                assert all(grid[leg["j"]] == leg["time"] for leg in receipt["legs"])
                row = inspect(t, receipt, market[t["symbol"]][0], alt, previous["records"].get(k))
                if row is not None:
                    records[k] = row
            assert {k for k, r in records.items() if r["outcome"] == "protected"} == previous["records"].keys()
            ledgers = accounts["periods"][n][label]["accounts"]
            stats = {key: positions(ledgers[key]["base"], records, previous["accounts"][key]) for key in old["keys"]}
            output[label] = dict(records=records, accounts=stats)
        print(n, [len(v["accounts"][old["locked"]]["amounts"]) for v in output.values()], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

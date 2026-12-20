"""Audit historical coverage of same-bar TP1 and protected sibling exits.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_sibling_order <directory>
Only check what the recorded price envelope identifies. No alternate replay,
new return, entry feature, cost adjustment or change to event priority.
"""
from collections import Counter
from math import fsum, isclose, isfinite, ulp
from pathlib import Path
import sys

from . import mac_v6_stop_range as prior

m, maker = prior.m, prior.prior
SOURCE = m.p.ROOT/"exp-spike-mac-v6-stop-range-okx26-20261220-v1"/"okx26-mac-v6-stop-range.json.gz"
SHA = "ae2982cc6ea93f55cbd548ff47695e75a3ef24a5a3d7b060a7fb7430fbcac1a8"


def constraints(side, initial, target, second, stop_fill, bar, before_expiry):
    """Check a sufficient price witness for an unresolved sibling, not a simulated fill.

    In side-signed prices the adverse extreme can precede TP1 while staying
    above the original stop. From the favorable extreme to the close the
    recorded protection price is then avoidable. TP2 must remain unreached.
    Require separation beyond one representation step on strict comparisons.
    """
    opening, low, high, close = bar
    if side not in (-1, 1) or not all(isfinite(x) and x > 0 for x in (*bar, initial, target, stop_fill)):
        raise ValueError("Invalid price or side")
    if not (low <= opening <= high and low <= close <= high):
        raise ValueError("Invalid bar")
    if second is not None and not (isfinite(second) and second > 0):
        raise ValueError("Invalid second target")
    worst, best = (low, high) if side == 1 else (high, low)

    def over(x, y):
        return side*(x-y) > max(ulp(x), ulp(y))

    return dict(open_before_target=over(target, opening), first_reached=side*(best-target) >= 0,
                original_clear=over(worst, initial), through_protection=over(stop_fill, worst),
                target_beyond_protection=over(target, stop_fill), close_clear=over(close, stop_fill),
                second_clear=second is None or over(second, best), before_expiry=before_expiry)


def inspect(ticket, stop_record, original, alternatives, grid):
    """Validate native sibling identity and read coverage from the original archived book."""
    assert ticket["symbol"] == stop_record["symbol"] == original["symbol"]
    assert ticket["side"] == stop_record["side"] == original["side"]
    legs = sorted(ticket["legs"], key=lambda x: x["key"].rsplit("/", 1)[-1])
    assert [leg["key"].rsplit("/", 1)[1] for leg in legs] == ["0", "1"]
    assert legs[0]["key"].rsplit("/", 1)[0] == legs[1]["key"].rsplit("/", 1)[0]
    for leg, old in zip(legs, original["legs"]):
        assert leg["j"] == old["j"] and leg["exit_price"] == old["fill"]
        assert leg["reason"] == old["reason"] and leg["exit_time"] == old["exit_time"]
        assert int(grid[leg["j"]]) == old["time"]
    a, b = legs
    if b["reason"] != 5:
        assert not any(leg["reason"] == 5 for leg in stop_record["legs"])
        return None
    assert a["reason"] == 4 and a["j"] <= b["j"] == ticket["last"]
    runner, = stop_record["legs"]
    assert runner["part"] == 1 and runner["reason"] == 5 and runner["fill"] == b["exit_price"]
    assert runner["j"] == b["j"] and runner["first_target_j"] == a["j"]
    assert runner["same_bar"] == (a["j"] == b["j"])
    if not runner["same_bar"]:
        return None
    bar = [runner[k] for k in ("opening", "low", "high", "close")]
    assert bar[:3] == [original["legs"][0][k] for k in ("opening", "low", "high")]
    side, stop = ticket["side"], ticket["stop"]
    first, second = ticket["targets"]
    assert [leg["target"] for leg in original["legs"]] == ticket["targets"]
    flags = constraints(side, stop, first, second, runner["fill"], bar, ticket["last"] < ticket["end_i"])
    key = m.chain.cap.key(ticket)
    other = alternatives.get(key)
    if other is not None:
        for k in ("event", "draw", "symbol", "i", "side", "stop", "targets", "end_i", "price"):
            assert other[k] == ticket[k]
    return dict(symbol=ticket["symbol"], side=side, last=ticket["last"], time=int(grid[ticket["last"]]),
                end_i=ticket["end_i"], bar=bar, original=stop, targets=ticket["targets"],
                protected_fill=runner["fill"], flags=flags, unresolved=all(flags.values()),
                ambiguous=[leg["ambiguous"] for leg in legs], alternative=other is not None)


def coverage(ledger, records, expected):
    """Use archived funding amounts only. Same-close assignments are not counterfactual losses."""
    fills = ledger["orders"]
    affected = {r["event"]: r["units"]*.5*records[r["event"]]["protected_fill"]
                for r in fills if r["event"] in records}
    assert len(affected) == expected["parents"] == expected["legs"]
    assert isclose(fsum(affected.values()), expected["amount"], rel_tol=1.e-12)
    possible = [k for k in affected if records[k]["unresolved"]]
    missing = [k for k in possible if not records[k]["alternative"]]
    simultaneous = {k: [r["event"] for r in fills if r["i"] == records[k]["last"]] for k in missing}
    return dict(amounts=affected, same_bar=len(affected), possible=len(possible), missing=missing,
                nominal=fsum(affected[k] for k in missing), simultaneous=simultaneous)


def main(root):
    target = root/"okx26-mac-v6-sibling-order.json.gz"
    if target.exists():
        raise FileExistsError(target)
    stops = m.p.archive(SOURCE, SHA)
    original = m.p.archive(prior.SOURCE, prior.SHA)
    old = m.p.archive(maker.SOURCE, maker.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert prior.SHA in stops["inputs"] and maker.SHA in original["inputs"] and m.policy.weeks.SHA in old["inputs"]
    for doc in (stops, original, old):
        assert all(result[k] == doc[k] for k in ("risk", "versions", "costs"))
        assert doc["windows"] == stops["windows"] and doc["keys"] == stops["keys"]
    for path in map(Path, [prior.__file__, maker.__file__, m.c.__file__]):
        assert stops["sources"][path.name] == m.o.sha(path)
    sources = dict(stops["sources"])
    for path in map(Path, [__file__, m.chain.cap.__file__, m.policy.weeks.__file__]):
        assert sources.setdefault(path.name, m.o.sha(path)) == m.o.sha(path)
    result.update(sources=sources, inputs=[*stops["inputs"], SHA], windows=stops["windows"],
                  keys=stops["keys"], locked=stops["locked"], periods={})
    for name in m.EARLIER+m.LATER:
        raw, _, broad, _, grid = start(name)
        book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
        alternatives = {m.chain.cap.key(t): t for t in book["alternative"]}
        assert len(alternatives) == len(book["alternative"])
        output = result["periods"][name] = {}
        for label, items in m.chain.cc.groups(book["tickets"]):
            quotes = {t["event"]: t for t in items}
            assert len(quotes) == len(items)
            prev = stops["periods"][name][label]
            receipts = original["periods"][name][label]["records"]
            assert receipts.keys() == prev["records"].keys()
            records = {}
            counts = Counter()
            for event, r in prev["records"].items():
                t = quotes[event]
                check = inspect(t, r, receipts[event], alternatives, grid)
                key = m.chain.cap.key(t)
                counts["parents"] += 1
                counts["flagged"] += int(any(leg["ambiguous"] for leg in t["legs"]))
                counts["archived"] += int(key in alternatives)
                counts["protected"] += int(any(leg["reason"] == 5 for leg in t["legs"]))
                if check is not None:
                    records[event] = check
            accounts = old["periods"][name][label]["accounts"]
            stats = {k: coverage(accounts[k]["base"], records, prev["accounts"][k]["same_bar"])
                     for k in stops["keys"]}
            output[label] = dict(records=records, accounts=stats, checks=dict(counts))
        print(name, [len(v["accounts"][stops["locked"]]["missing"]) for v in output.values()], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

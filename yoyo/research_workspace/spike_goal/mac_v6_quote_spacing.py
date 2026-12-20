"""Test trailing price spacing before reservation on the existing Mac two-seat book.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_quote_spacing <directory>
Use the signed Nautilus receipts and the three fixed reference accounts. Future
prints are joined to the two funded rosters only after both have been decided.
"""
from decimal import Decimal
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_open_gap as gap
from . import mac_v6_week_influence as week

m, cover, prior = week.m, week.cover, week.prior
SOURCE = m.p.ROOT/"exp-spike-mac-v6-open-gap-okx26-20261220-v1"/"okx26-mac-v6-open-gap.json.gz"
DIGEST = "650d91b1d65faf9591f7ab0a57fdcc542f6525da2c7546951cc0d678bc6877dd"


def spacing(closes):
    """Use 289 consecutive M5 closes through the delayed quote, exactly one day of intervals.

    Use the minimum positive distance among distinct observed prices. Sparse
    prices can overstate the exchange tick. Never impute missing history.
    """
    if len(closes) != 289 or not np.isfinite(closes).all() or min(closes) <= 0:
        raise ValueError("Incomplete or invalid one-day quote history")
    prices = sorted({Decimal(str(float(v))) for v in closes})
    quote = Decimal(str(float(closes[-1])))
    step = min((b-a for a, b in zip(prices, prices[1:])), default=None)
    return dict(distinct=len(prices), gap=str(step) if step is not None else None,
                keep=step is not None and step <= Decimal(str(m.c.SLIP))*quote)


def observe(row, closes, grid):
    """Limit the feature input to closed prices and the quote timestamp."""
    i = row["i"]
    if i < 288 or i >= len(closes) or i >= len(grid) or row["price"] != closes[i]:
        raise ValueError("Missing or mismatched delayed quote")
    if not np.all(np.diff(grid[i-288:i+1]) == m.o.FIVE):
        raise ValueError("Nonconsecutive price history")
    return dict(i=i, start=int(grid[i-288]), time=int(grid[i]), **spacing(closes[i-288:i+1]))


def select(rows, market, grid):
    proof, selected = {}, []
    for row in rows:
        closes = market[row["symbol"]][0]
        i, event = row["i"], row["event"]
        proof[event] = observe(row, closes[:i+1], grid[:i+1])
        if proof[event]["keep"]:
            selected.append(row)
    assert len(proof) == len(rows)
    return proof, selected


def gaps(records, account):
    """Join ex-post market labels only to a settled funding list."""
    orders = account["orders"]
    labels = {o["event"]: records[o["event"]] for o in orders}
    return dict(**gap.summarize(labels), notional=gap.weight(labels, orders))


def compare(rows, tape, grid, market, events, references, observed, folder, bars, *,
            screen=select, arm="spacing"):
    assert prior.stream(rows) == events
    proof, selected = screen(rows, market, grid)
    excluded = {k for k, v in proof.items() if not v["keep"]}
    output = dict(proof=proof, accounts={})
    legs = {r["event"]: r for r in rows}
    assert observed["records"].keys() == legs.keys()
    for key in cover.KEYS:
        ref = references[key]["base"]
        assert ref["stress"]["end"] == ref["end"]
        _, _, base = week.account(rows, tape, grid, key, legs, bars)
        week.check_full(base, ref, ref["orders"])
        _, orders, test = week.account(selected, tape, grid, key, legs, bars)
        assert not test["insolvent"]
        fraction, cfg = key.split("@")
        test["audit"] = m.audit(selected, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction)
        diff = week.influence(base, test, excluded)
        for account in (base, test):
            account["gaps"] = gaps(observed["records"], account)
            account["passed"] = week.qualified(account)
            if bars is not None:
                account["stress_passed"] = week.qualified(account, stress=True)
        if key == cover.KEYS[1]:
            assert [t["event"] for t in base["orders"]] == observed["funded"]
            assert base["gaps"] == dict(observed["funded_quotes"], notional=observed["notional"])
        output["accounts"][key] = {"base": base, arm: test, "influence": diff}
    return output


def main(root):
    generate(root/"okx26-mac-v6-quote-spacing.json.gz", "spacing", compare)


def generate(target, arm, evaluate, extra_sources=(), verify=None):
    """Reuse quote-time admission, archived next-open labels and three fixed accounts."""
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(gap.ref.REFERENCE, gap.ref.DIGEST)
    original = m.p.archive(prior.ceiling.REFERENCE, prior.ceiling.DIGEST)
    labels = m.p.archive(SOURCE, DIGEST)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == old[k] == original[k] == labels[k] for k in ("risk", "versions", "costs"))
    assert labels["locked"] == old["locked"] == cover.KEYS[1] and original["keys"] == list(cover.KEYS)
    assert labels["stress_bars"] == old["stress_bars"] and old["windows"] == labels["windows"]
    assert {k: tuple(v) for k, v in old["windows"].items()} == m.chain.WINDOWS
    sources = dict(labels["sources"])
    for path in map(Path, [prior.__file__, cover.__file__, gap.__file__, m.__file__, m.src.__file__,
                           m.c.__file__, m.RULE]):
        assert sources[path.name] == m.o.sha(path)
    for path in map(Path, [week.__file__, __file__, *extra_sources]):
        sources[path.name] = m.o.sha(path)
    result.update(inputs=[*labels["inputs"], DIGEST, prior.ceiling.DIGEST], sources=sources,
                  keys=cover.KEYS, locked=old["locked"], windows=old["windows"], counts=old["counts"],
                  stress_bars=old["stress_bars"], periods={},
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        for name in m.EARLIER + m.LATER:
            inputs = start(name)
            raw, _, broad, market, grid = inputs
            assert m.ranges(inputs, folder, name) == old["stress_bars"][name]
            with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as file:
                bars = dict(file)
            book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
            alternative = {m.chain.cap.key(t): t for t in book["alternative"]}
            output = result["periods"][name] = {}
            for label, items in m.chain.cc.groups(book["tickets"]):
                events = old["periods"][name][label]["events"]
                quotes = {v["event"]: v["payer"] for v in events if v["kind"]}
                subset = [t for t in items if t["event"] in quotes]
                adverse = m.chain.cap.downside(subset, alternative)
                assert len(subset) == len(adverse) and all(a is b for a, b in zip(subset, adverse))
                rows, tape = m.src.pack_rows(subset, {k for k, v in quotes.items() if v}, market, grid)
                tickets = {t["event"]: t for t in subset}
                for row in rows:
                    t = tickets[row["event"]]
                    row.update(side=t["side"], release=[leg["j"] for leg in t["legs"]])
                output[label] = evaluate(rows, tape, grid, market, events, original["periods"][name][label],
                                         labels["periods"][name][label], folder, bars if label == "all" else None)
            print(name, [(k, round(v[arm]["end"], 2), round(v[arm]["max_dd"]*100, 2))
                         for k, v in output["all"]["accounts"].items()], flush=True)
    if verify:
        verify(result)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

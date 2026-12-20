"""Check whether overlapping BTC-relative moves explain second-entry risk.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_peer_relative <directory>
Use original signed Nautilus receipts. At each delayed quote, a second payer
with aligned BTC-relative returns takes a virtual seat instead of funding.
"""
from math import fsum, isclose, log
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_virtual_ceiling as source

m, cover, priority, ceiling = source.m, source.cover, source.priority, source.ceiling
BTC = "BTC-USDT-SWAP"


def relative(a, b, market, grid, at, *, independent=False):
    """Use 289 completed 5m closes through quote at, with side fixed at confirmation.

    No rate, volume, fee, future exit or outcome enters this comparison.
    A position in BTC itself has zero deviation from the reference.
    """
    left = at-288
    if left < 0 or at >= len(grid) or not np.all(np.diff(grid[left:at+1]) == m.o.FIVE):
        raise ValueError("Need one uninterrupted day of 5m data")
    if a["symbol"] == b["symbol"] or any(t["side"] not in (-1, 1) for t in (a, b)):
        raise ValueError("Expected distinct symbols and signed directions")
    paths = [market[s][0][left:at+1] for s in (a["symbol"], b["symbol"], BTC)]
    if any(len(v) != 289 or not np.isfinite(v).all() or min(v) <= 0 for v in paths):
        raise ValueError("Invalid peer or benchmark history")
    if independent:
        x, y, z = [[log(v/u) for u, v in zip(p, p[1:])] for p in paths]
        dot = fsum((i-k)*(j-k) for i, j, k in zip(x, y, z))
    else:
        x, y, z = np.diff(np.log(np.asarray(paths)), axis=1)
        dot = fsum((x-z)*(y-z))
    score = a["side"]*b["side"]*dot
    return dict(first=int(grid[left]), cutoff=int(grid[at]), score=score, keep=score <= 0)


def decide(events, measure, declined=frozenset()):
    """Reserve rejected payers without treating them as funded peers."""
    seats, decisions = {}, []
    for msg in events:
        name, symbol, at = msg["event"], msg["symbol"], msg["time"]
        if not msg["kind"]:
            if symbol in seats and seats[symbol][0] == name:
                del seats[symbol]
            continue
        peer, test = None, None
        if symbol in seats:
            status = "symbol"
        elif len(seats) == 2:
            status = "capacity"
        else:
            if msg["payer"]:
                peer = next((k for k, paid in seats.values() if paid), None)
                if peer is not None:
                    test = measure(peer, name, at)
            allow = msg["payer"] and (test is None or test["keep"])
            if allow and name in declined:
                status = "budget"
            else:
                status = "funded" if allow else "virtual"
                seats[symbol] = name, allow
        decisions.append(dict(event=name, i=at, peer=peer, test=test, status=status))
    return decisions


def path(events, measure, params, fraction):
    """Handle the first zero-budget refusal before considering any later decision."""
    declined = set()
    while True:
        decisions = decide(events, measure, declined)
        expected = {r["event"]: r["status"] for r in decisions}
        gate = {k: v in ("funded", "budget") for k, v in expected.items()}
        ledger = m.weights(*params, variant=fraction, second_eligible=gate)
        actual = ledger[3]
        if actual == expected:
            return decisions, gate, ledger
        key = next(k for k in expected if actual.get(k) != expected[k])
        assert expected[key] == "funded" and actual[key] == "budget" and key not in declined
        declined.add(key)


def verify(events, terms, decisions, market, grid):
    """Rebuild each prefix on physically clipped data and independently calculated returns."""
    cuts = {r["i"] for r in decisions if r["test"] is not None}
    cache = {}
    for cut in sorted(cuts):
        def measure(a, b, i):
            assert i <= cut
            if (a, b, i) not in cache:
                clipped = {s: (market[s][0][:i+1],) for s in [terms[a]["symbol"], terms[b]["symbol"], BTC]}
                cache[a, b, i] = relative(terms[a], terms[b], clipped, grid[:i+1], i, independent=True)
            return cache[a, b, i]

        expected = [d for d in decisions if d["i"] <= cut]
        declined = {d["event"] for d in expected if d["status"] == "budget"}
        replay = decide([e for e in events if e["time"] <= cut], measure, declined)
        assert len(replay) == len(expected)
        for x, y in zip(replay, expected):
            if x["test"]:
                assert isclose(x["test"]["score"], y["test"]["score"], abs_tol=1e-14)
                x["test"] = dict(x["test"], score=y["test"]["score"])
            assert x == y
    return sorted(cuts)


def compare(rows, tape, grid, events, tickets, market, ref, folder, bars):
    assert priority.stream(rows) == events
    terms = {k: cover.coverage(t) for k, t in tickets.items()}
    directions = {k: dict(side=t["side"], symbol=t["symbol"]) for k, t in tickets.items()}
    index = {t["event"]: t for t in rows}

    def measure(peer, event, at):
        return relative(directions[peer], directions[event], market, grid, at)

    out = {}
    for key in cover.KEYS:
        original = ref[key]["base"]
        fraction, cfg = key.split("@")
        scale = int(cfg.split("x")[1])
        params = rows, tape, len(grid), 2, scale
        nav, nominal, fills, status = m.weights(*params, variant=fraction)
        base = m.metrics(rows, nav, nominal, fills, status, 2, scale)
        base.update(cover.attribution(rows, tape, fills, nav, grid, terms))
        cover.check_original(base, original, original["orders"])
        assert original["stress"]["end"] == original["end"]
        if bars is not None:
            base["intrabar"] = original["intrabar"]
        decisions, gate, ledger = path(events, measure, params, fraction)
        nav, nominal, orders, states = ledger
        test = m.metrics(rows, nav, nominal, orders, states, 2, scale)
        assert not test["insolvent"]
        test.update(cover.attribution(rows, tape, orders, nav, grid, terms))
        test["movement"] = priority.movement(base, test)
        if "budget" not in status.values() and "budget" not in states.values():
            assert not test["movement"]["added"]
        test["decisions"] = decisions
        test["old_interval_dd"] = 1-nav[base["low"]]/nav[base["high"]]
        test["prefixes"] = verify(events, directions, decisions, market, grid)
        test["audit"] = m.audit(rows, tape, grid, cfg, orders, folder/"risk", folder/"seat",
                                fraction, second_eligible=gate)
        if bars is not None:
            test["intrabar"] = m.intrabar(nav, orders, index, bars)
            assert test["intrabar"]["wick_dd"] >= test["max_dd"]-1e-9
        out[key] = dict(base=base, relative=test)
    return out


def run(target, evaluate, files):
    """Supply immutable five-calendar clock data and the three archived base accounts."""
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(source.REFERENCE, source.DIGEST)
    original = m.p.archive(ceiling.REFERENCE, ceiling.DIGEST)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert old["locked"] == ceiling.LOCKED and list(cover.KEYS) == original["keys"]
    assert all(result[k] == old[k] == original[k] for k in ("risk", "versions", "costs"))
    assert {k: tuple(v) for k, v in old["windows"].items()} == m.chain.WINDOWS
    for path in map(Path, [priority.__file__, cover.__file__, m.__file__, m.src.__file__, m.c.__file__, m.RULE]):
        assert old["sources"][path.name] == m.o.sha(path)
    sources = {**old["sources"], **{p.name: m.o.sha(p) for p in map(Path, [__file__, *files])}}
    result.update(locked=ceiling.LOCKED, windows=old["windows"], counts=old["counts"], sources=sources,
                  inputs=[*old["inputs"], source.DIGEST, ceiling.DIGEST], stress_bars=old["stress_bars"],
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True), periods={})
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
                for r in rows:
                    t = tickets[r["event"]]
                    r.update(side=t["side"], release=[leg["j"] for leg in t["legs"]])
                output[label] = evaluate(rows, tape, grid, events, tickets, market,
                                         original["periods"][name][label], folder,
                                         bars if label == "all" else None)
            print("verified", name, flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    run(Path(sys.argv[1])/"okx26-mac-v6-peer-relative.json.gz", compare, [])

"""Test a prior-close net contribution gate on the original two-seat Mac calendar.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_peer_profit <directory>
Use archived Nautilus legs and the signed quote tape. A rejected request still
holds a virtual seat. No risk setting or equity path is selected in this study.
"""
from math import fsum, isclose
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_virtual_ceiling as source

m, cover, priority, ceiling = source.m, source.cover, source.priority, source.ceiling


def previous(ticket, market, quote):
    """Return net R up to quote-1 from fills already closed and open legs marked at that close.

    Use price, side, risk, entry and closed-leg receipts, closes and funding rates
    from entry+1 through quote-1. Do not charge a hypothetical exit on open legs.
    """
    start, end = ticket["i"], quote-1
    assert start <= quote
    if start == quote:
        return None
    closes, rates = market[ticket["symbol"]]
    price, risk = ticket["price"], ticket["risk"]
    funding = fsum(closes[start+1:quote]*rates[start+1:quote])
    change = ticket["side"]*(closes[end]-price-funding)-(m.c.SLIP+m.c.TAKER)*price
    return .5*fsum(leg["net"] if leg["j"] <= end else change/risk for leg in ticket["legs"])


def decide(events, mark, declined=frozenset()):
    """Handle current releases before quotes. Read a peer's previous mark only on an eligible request."""
    seats, decisions = {}, []
    for v in events:
        key, symbol, now = v["event"], v["symbol"], v["time"]
        if not v["kind"]:
            if symbol in seats and seats[symbol][0] == key:
                del seats[symbol]
            continue
        peer, value = None, None
        if symbol in seats:
            status = "symbol"
        elif len(seats) == 2:
            status = "capacity"
        else:
            if v["payer"]:
                peer = next((k for k, funded in seats.values() if funded), None)
                if peer is not None:
                    value = mark(peer, now)
                    assert value is None or np.isfinite(value)
            allow = v["payer"] and (peer is None or (value is not None and value > 0))
            if allow and key in declined:
                status = "budget"
            else:
                status = "funded" if allow else "virtual"
                seats[symbol] = (key, allow)
        decisions.append(dict(event=key, i=now, status=status, peer=peer, prior_net_r=value))
    return decisions


def verify(rows, tape, events, decisions):
    """Replay every affected prefix on standalone signed increments without the current mark."""
    index = {r["event"]: r for r in rows}
    checks = {v["i"] for v in decisions if v["peer"] is not None}
    checks.add(events[len(events)//2]["time"])
    for cut in sorted(checks):
        def mark(key, now):
            t = index[key]
            start, diff = t["offset"], now-t["i"]
            assert 0 <= diff and now <= cut and t["payer"]
            if not diff:
                return None
            coeff = min(m.c.RISK, m.c.CAP*t["risk"]/t["price"])
            return fsum(tape[start:start+diff, 0])/coeff

        expected = [d for d in decisions if d["i"] <= cut]
        declined = {d["event"] for d in expected if d["status"] == "budget"}
        earlier = decide([e for e in events if e["time"] <= cut], mark, declined)
        assert len(earlier) == len(expected)
        for a, b in zip(earlier, expected):
            x = a.pop("prior_net_r")
            y = b["prior_net_r"]
            assert all(b[k] == a[k] for k in a)
            assert x is y or isclose(x, y, abs_tol=1e-9)
    return sorted(checks)


def funded_path(events, mark, params, fraction):
    """Resolve the earliest zero-budget refusal before using any later admission."""
    declined = set()
    while True:
        decisions = decide(events, mark, declined)
        states = {r["event"]: r["status"] for r in decisions}
        gate = {k: status in ("funded", "budget") for k, status in states.items()}
        ledger = m.weights(*params, variant=fraction, second_eligible=gate)
        actual = ledger[3]
        if actual == states:
            return decisions, gate, ledger
        key = next(k for k in states if states[k] != actual.get(k))
        assert states[key] == "funded" and actual[key] == "budget" and key not in declined
        declined.add(key)


def compare(rows, tape, grid, events, tickets, market, ref, folder, bars):
    assert priority.stream(rows) == events
    terms = {k: cover.coverage(t) for k, t in tickets.items()}
    out = dict(accounts={})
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
        base["budget_skips"] = [k for k, v in status.items() if v == "budget"]
        decisions, gate, ledger = funded_path(events, lambda k, i: previous(tickets[k], market, i),
                                              params, fraction)
        nav, nominal, fills, status = ledger
        result = m.metrics(rows, nav, nominal, fills, status, 2, scale)
        assert not result["insolvent"]
        result.update(cover.attribution(rows, tape, fills, nav, grid, terms))
        result["movement"] = priority.movement(base, result)
        if not base["budget_skips"] and "budget" not in status.values():
            assert not result["movement"]["added"]
        result["decisions"] = decisions
        result["prefixes"] = verify(rows, tape, events, decisions)
        result["audit"] = m.audit(rows, tape, grid, cfg, fills, folder/"risk", folder/"seat",
                                  fraction, second_eligible=gate)
        if bars is not None:
            result["intrabar"] = m.intrabar(nav, fills, {r["event"]: r for r in rows}, bars)
            assert result["intrabar"]["wick_dd"] >= result["max_dd"]-1e-9
        out["accounts"][key] = dict(base=base, peer_profit=result)
    return out


def main(root):
    target = root/"okx26-mac-v6-peer-profit.json.gz"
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
    result.update(locked=ceiling.LOCKED, windows=old["windows"], counts=old["counts"],
                  inputs=[*old["inputs"], source.DIGEST, ceiling.DIGEST], stress_bars=old["stress_bars"],
                  sources={**old["sources"], Path(__file__).name: m.o.sha(Path(__file__))},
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
                ref = original["periods"][name][label]
                output[label] = compare(rows, tape, grid, events, tickets, market, ref, folder,
                                        bars if label == "all" else None)
            print(name, [(k, round(v["peer_profit"]["end"], 2), round(v["peer_profit"]["max_dd"]*100, 2))
                         for k, v in output["all"]["accounts"].items()], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

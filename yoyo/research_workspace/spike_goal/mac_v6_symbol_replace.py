"""Test same-symbol virtual replacement at the incoming Mac plan's original quote.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_symbol_replace <directory>
The observer sees only the current quote, received releases and budget
refusals. The signed Nautilus tapes and all funded exit times are unchanged.
"""
from collections import Counter
from pathlib import Path
import sys

from . import mac_v6_peer_relative as prior
from . import mac_v6_week_influence as week

m, cover = prior.m, prior.cover


def decide(events, replace, declined=frozenset()):
    """Release by exact ID. A new payer may take a virtual seat only on its own symbol."""
    held, decisions = {}, []
    for update in events:
        event, sym = update["event"], update["symbol"]
        current = held.get(sym)
        if not update["kind"]:
            if current and current["event"] == event:
                del held[sym]
            continue
        conflict, displaced = None, None
        if current:
            conflict = "same_paid" if current["payer"] else "same_virtual"
        elif len(held) == 2:
            conflict = "full_paid" if all(t["payer"] for t in held.values()) else "full_virtual"
        allowed = conflict is None or (replace and conflict == "same_virtual" and update["payer"])
        if not allowed:
            status = "symbol" if current else "capacity"
        elif event in declined:
            assert update["payer"]
            status = "budget"
        else:
            if current:
                displaced = current["event"]
            status = "funded" if update["payer"] else "virtual"
            held[sym] = update
        assert len(held) <= 2
        decisions.append(dict(event=event, i=update["time"], payer=update["payer"], status=status,
                              conflict=conflict, displaced=displaced))
    return decisions


def counts(decisions):
    return dict(Counter(d["conflict"] or d["status"] for d in decisions if d["payer"]))


def clipped(events, decisions):
    """Check both sides of every eligible collision, including any failed replacement."""
    cuts = {events[len(events)//2]["time"]}
    for row in decisions:
        if row["payer"] and (row["conflict"] == "same_virtual" or row["status"] == "budget"):
            cuts.update((row["i"]-1, row["i"]))
    for cut in sorted(cuts):
        past = [r for r in decisions if r["i"] <= cut]
        refused = {r["event"] for r in past if r["status"] == "budget"}
        assert decide([e for e in events if e["time"] <= cut], True, refused) == past
    return sorted(cuts)


def resolve(events, rows, tape, n, fraction, scale):
    """Price admitted payers, replaying after the first newly observed budget rejection."""
    refused = set()
    while True:
        decisions = decide(events, True, refused)
        states = {d["event"]: d["status"] for d in decisions}
        requests = [r for r in rows if states[r["event"]] in ("funded", "budget")]
        assert all(t["payer"] for t in requests)
        ledger = m.weights(requests, tape, n, 2, scale, variant=fraction)
        actual = ledger[3]
        mismatch = next((r["event"] for r in requests if actual.get(r["event"]) != states[r["event"]]), None)
        if mismatch is None:
            return decisions, states, requests, ledger
        assert states[mismatch] == "funded" and actual[mismatch] == "budget" and mismatch not in refused
        refused.add(mismatch)


def compare(rows, tape, grid, events, tickets, market, ref, folder, bars):
    assert prior.priority.stream(rows) == events
    index = {r["event"]: r for r in rows}
    out = {}
    for key in cover.KEYS:
        original = ref[key]["base"]
        fraction, cfg = key.split("@")
        scale = int(cfg.split("x")[1])
        nav, nominal, fills, states = m.weights(rows, tape, len(grid), 2, scale, variant=fraction)
        base = m.metrics(rows, nav, nominal, fills, states, 2, scale)
        base["orders"] = [dict(v, net=v["risk"]*index[v["event"]]["pnl"]["net"]) for v in fills]
        if bars is not None:
            base["intrabar"] = m.intrabar(nav, fills, index, bars)
        week.check_full(base, original, original["orders"])
        assert original["stress"]["end"] == original["end"]
        standard = decide(events, False, {k for k, s in states.items() if s == "budget"})
        assert states == {d["event"]: d["status"] for d in standard}
        base["counts"] = counts(standard)
        decisions, states, requests, ledger = resolve(events, rows, tape, len(grid), fraction, scale)
        nav, nominal, fills, _ = ledger
        trial = m.metrics(rows, nav, nominal, fills, states, 2, scale)
        assert not trial["insolvent"]
        trial["orders"] = [dict(v, net=v["risk"]*index[v["event"]]["pnl"]["net"]) for v in fills]
        trial["counts"] = counts(decisions)
        trial["prefixes"] = clipped(events, decisions)
        trial["movement"] = prior.priority.movement(base, trial)
        trial["replacements"] = [d for d in decisions if d["displaced"]]
        trial["refused"] = [d for d in decisions if d["status"] == "budget"]
        for d in trial["replacements"]:
            old, new = index[d["displaced"]], index[d["event"]]
            assert not old["payer"] and new["payer"] and old["symbol"] == new["symbol"]
            assert old["i"] <= d["i"] == new["i"] < old["last"]
            assert states[old["event"]] == "virtual" and states[new["event"]] == "funded"
        if bars is not None:
            trial["intrabar"] = m.intrabar(nav, fills, index, bars)
            assert trial["intrabar"]["wick_dd"] >= trial["max_dd"]-1e-9
        trial["audit"] = m.audit(requests, tape, grid, cfg, fills, folder/"risk", folder/"seat", fraction)
        out[key] = dict(base=base, replacement=trial)
    return out


if __name__ == "__main__":
    prior.run(Path(sys.argv[1])/"okx26-mac-v6-symbol-replace.json.gz", compare, [__file__, week.__file__])

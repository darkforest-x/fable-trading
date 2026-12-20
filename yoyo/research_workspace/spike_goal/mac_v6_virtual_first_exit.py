"""Test first-leg release for virtual reservations only on the signed Mac calendar.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_virtual_first_exit <directory>
The independent observer is sent one completed exit at a time. No future
release schedule, target outcome or PnL is passed with a quote.
"""
from pathlib import Path
import sys

from . import mac_v6_peer_relative as prior
from . import mac_v6_week_influence as week

m, cover = prior.m, prior.cover


def notices(rows):
    """Deliver exits before quotes, breaking quote ties by the original score and ID."""
    out = []
    for t in rows:
        assert len(t["release"]) == 2 and t["last"] == max(t["release"]) and min(t["release"]) > t["i"]
        key = dict(event=t["event"], symbol=t["symbol"])
        out.append(dict(key, time=t["i"], quote=True, payer=t["payer"], score=t["score"]))
        out.extend(dict(key, time=i, quote=False) for i in t["release"])
    return sorted(out, key=lambda r: (r["time"], r["quote"], -r.get("score", 0), r["event"]))


def observe(stream, budget, early):
    """Count completed legs by order ID, including same-symbol replacements."""
    held, states, advanced = {}, {}, {}
    for update in stream:
        key, symbol = update["event"], update["symbol"]
        position = held.get(symbol)
        if not update["quote"]:
            if position is None or position["event"] != key:
                continue
            position["left"] -= 1
            if not position["left"] or (early and not position["payer"]):
                if position["left"]:
                    advanced[key] = update["time"]
                del held[symbol]
            continue
        if position is not None:
            states[key] = "symbol"
        elif len(held) == 2:
            states[key] = "capacity"
        elif key in budget:
            assert update["payer"]
            states[key] = "budget"
        else:
            states[key] = "funded" if update["payer"] else "virtual"
            held[symbol] = dict(event=key, payer=update["payer"], left=2)
    return states, advanced


def reservation_times(rows):
    """Translate the first exit notification into a seat end without touching any funded leg."""
    return [r if r["payer"] else dict(r, last=min(r["release"])) for r in rows]


def check(rows, stream, states, *, early):
    budget = {k for k, state in states.items() if state == "budget"}
    observed, first = observe(stream, budget, early)
    assert states == observed
    if not early:
        return {}
    changed = {r["event"]: first[r["event"]] for r in rows
               if r["event"] in first and first[r["event"]] < r["last"]}
    cuts = {stream[len(stream)//2]["time"]}
    for i in changed.values():
        cuts.update([i-1, i])
    for cut in sorted(cuts):
        prefix = [t for t in stream if t["time"] <= cut]
        ids = {t["event"] for t in prefix if t["quote"]}
        assert observe(prefix, budget & ids, True) == (
            {k: states[k] for k in ids}, {k: at for k, at in first.items() if at <= cut})
    return dict(advanced=changed, prefixes=sorted(cuts), budget=sorted(budget))


def compare(rows, tape, grid, events, tickets, market, ref, folder, bars):
    assert prior.priority.stream(rows) == events
    stream = notices(rows)
    trial = reservation_times(rows)
    legs = {r["event"]: r for r in rows}
    out = {}
    for key in cover.KEYS:
        original = ref[key]["base"]
        fraction, cfg = key.split("@")
        scale = int(cfg.split("x")[1])
        pair = out[key] = {}
        for name, batch in (("base", rows), ("early", trial)):
            nav, nominal, fills, states = m.weights(batch, tape, len(grid), 2, scale, variant=fraction)
            account = m.metrics(batch, nav, nominal, fills, states, 2, scale)
            assert not account["insolvent"]
            account.update(check(rows, stream, states, early=name == "early"))
            account["orders"] = [dict(v, net=v["risk"]*legs[v["event"]]["pnl"]["net"]) for v in fills]
            if bars is not None:
                account["intrabar"] = m.intrabar(nav, fills, legs, bars)
                assert account["intrabar"]["wick_dd"] >= account["max_dd"]-1e-9
            if name == "base":
                week.check_full(account, original, original["orders"])
                assert original["stress"]["end"] == original["end"]
            else:
                account["movement"] = prior.priority.movement(pair["base"], account)
                account["audit"] = m.audit(batch, tape, grid, cfg, fills, folder/"risk", folder/"seat", fraction)
            pair[name] = account
    return out


if __name__ == "__main__":
    prior.run(Path(sys.argv[1])/"okx26-mac-v6-virtual-first-exit.json.gz", compare, [__file__, week.__file__])

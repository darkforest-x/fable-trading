"""Separate unpaired source trades from seat displacement and compound sizing.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_match_coverage <directory>
No new fills or portfolio choices. Pair availability and shifted times are
retrospective audit fields and may never restrict the original entry stream.
"""
from collections import Counter
from math import fsum, isclose
from pathlib import Path
import sys

from . import mac_v6_room_grid as panel
from . import mac_v6_second_release as release
from . import mac_v6_window_edges as edge

m, h = panel.m, panel.h
IDENTITY = m.p.ROOT/"exp-spike-mac-v6-window-identity-okx26-20261220-v1"/"okx26-mac-v6-window-identity.json.gz"
ID_SHA = "2a6c0e4a42061099d8d64b1b41f7b42bf0bcc43d279dd66f955136aca9e7a91c"
PAIRS = m.p.ROOT/"exp-spike-mac-v6-paired-gap-okx26-20261220-v1"/"okx26-mac-v6-paired-gap.json.gz"
PAIR_SHA = "d71e2340839b2b0d4ef8e43e0b5d144a552eed1a71427358e2797112af57522f"


def classes(row):
    safe = h.within(row)
    wealth = not row["insolvent"] and row["end"] > m.TARGET
    return dict(safe=safe, wealth=wealth, both=safe and wealth)


def transition(before, after):
    if before.keys() != after.keys() or not before:
        raise ValueError("Require the same nonempty key set")
    output = {}
    for field in ("safe", "wealth", "both"):
        a, b = [{k for k, r in group.items() if classes(r)[field]} for group in (before, after)]
        output[field] = dict(all=len(a), matched=len(b), lost=sorted(a-b), gained=sorted(b-a), shared=len(a & b))
    return output


def compare_panel(groups):
    keys = h.grid_keys()
    assert len(keys) == 800 and set(groups) == set(h.CLOCKS)
    for clock in groups.values():
        assert clock.keys() == keys.keys()
        for k, r in clock.items():
            assert (r["slots"], r["scale"]) == keys[k]
    pairs = {"all": groups["all"], "matched": groups["matched"]}
    by_limit = {}
    for limit in m.src.LIMITS:
        subset = [{k: v for k, v in group.items() if v["slots"] == limit} for group in pairs.values()]
        by_limit[str(limit or "unlimited")] = transition(*subset)
    return dict(gates=transition(*pairs.values()), by_limit=by_limit, difference=panel.difference(*pairs.values()),
                qualified={l: sorted(k for k, r in g.items() if classes(r)["both"]) for l, g in groups.items()})


def reconstruct(records, account):
    """Recover statuses from original priority, final releases and signed funding receipts."""
    orders = {o["event"]: o for o in account["orders"]}
    assert len(orders) == account["trades"] and orders.keys() <= records.keys()
    ordered = sorted(records, key=lambda k: (records[k]["time"], -records[k]["score"], k))
    seats, states = {}, {}
    for k in ordered:
        r = records[k]
        at, s = r["time"], r["symbol"]
        seats = {coin: v for coin, v in seats.items() if v[0] > at}
        if s in seats:
            status = "symbol"
        elif len(seats) == 2:
            status = "capacity"
        elif not r["payer"]:
            status = "virtual"
        elif k in orders:
            status = "funded"
            o = orders[k]
            assert o["i"] == r["i"] and isclose(o["net"], r["net"]*o["risk"], abs_tol=1.e-6)
        else:
            status = "budget"
        assert (status == "funded") == (k in orders)
        states[k] = dict(status=status, held=[v[1] for v in seats.values()])
        if status in ("virtual", "funded"):
            assert r["final"] > at
            seats[s] = (r["final"], k)
    assert dict(Counter(x["status"] for x in states.values())) == account["status"]
    assert [k for k in states if k in orders] == list(orders)
    assert isclose(fsum(o["net"] for o in orders.values()), account["end"]-m.c.CAPITAL, abs_tol=1.e-6)
    return states


def trace(initial, paired, excluded):
    """A deleted funded order, a displaced paired order and new sizing are disjoint effects."""
    x, y = [{t["event"]: t for t in a["orders"]} for a in (initial, paired)]
    assert excluded.isdisjoint(y)
    removed = sorted(excluded & x.keys())
    displaced = sorted(x.keys()-y.keys()-excluded)
    added = sorted(y.keys()-x.keys())
    common = sorted(x.keys() & y.keys())
    direct = fsum(x[k]["net"] for k in removed)
    lost = fsum(x[k]["net"] for k in displaced)
    gained = fsum(y[k]["net"] for k in added)
    sizing = fsum(y[k]["net"]-x[k]["net"] for k in common)
    delta = paired["end"]-initial["end"]
    assert isclose(delta, -direct-lost+gained+sizing, abs_tol=1.e-6)
    return dict(direct=removed, direct_net=direct, displaced=displaced, displaced_net=lost,
                added=added, added_net=gained, common=len(common), sizing=sizing, delta=delta)


def identities(calendar, entries, matched):
    """Pairing may use either side of the source time. Never infer entry eligibility from it."""
    original = {k: t for k, t in calendar.items() if t["ranked"]}
    assert original.keys() == entries["all"].keys()
    assert all(matched.keys() == entries[l].keys() for l in h.CLOCKS[1:])
    result = {}
    for k, t in original.items():
        r = entries["all"][k]
        symbol, at, end, side = t["contract"][:4]
        assert (symbol, at, t["model"], t["payer"]) == (r["symbol"], r["time"], r["model"], r["payer"])
        times = []
        if k in matched:
            x = matched[k]
            assert entries["matched"][k] == r
            assert isclose(x["matched"]["net"], t["net"], abs_tol=1.e-9)
            assert (x["symbol"], x["payer"], x["signal"], x["side"]) == (symbol, t["payer"], t["signal"], side)
            assert x["span"]*m.o.FIVE == end-at
            for l in h.CLOCKS[1:]:
                v = entries[l][k]
                assert v["i"] == x[l]["i"] and v["time"] == x[l]["time"] and v["payer"] == t["payer"]
                if l != "matched":
                    assert (v["time"] < t["signal"]) == x[l]["before_source"]
                    assert abs(v["time"]-at) > end-at
                    times.append(v["time"])
        result[k] = dict(symbol=symbol, time=at, i=r["i"], expiry=end, score=t["score"], side=side,
                         payer=t["payer"], final=t["final"], net=t["net"], model=t["model"], controls=times)
    return result


def detail(records, groups, accounts, key):
    full = accounts["all"]
    matched = accounts["matched"]
    shared = {k: v for k, v in records.items() if v["controls"]}
    missing = records.keys()-shared.keys()
    x = reconstruct(records, full)
    y = reconstruct(shared, matched)
    effects = trace(full, matched, missing)
    changes = {k: [x[k], y[k]] for k in sorted(shared) if x[k]["status"] != y[k]["status"]}
    fields = ("trades", "win", "end", "max_dd", "components")
    for label, a in accounts.items():
        release.prior.cover.check_original(a, groups[label][key], None)
    return dict(missing={k: x[k] for k in sorted(missing)}, effects=effects, changes=changes,
                controls={l: {k: a[k] for k in fields} for l, a in accounts.items()})


def main(root):
    target = root/"okx26-mac-v6-match-coverage.json.gz"
    if target.exists():
        raise FileExistsError(target)
    sources = [(IDENTITY, ID_SHA), (PAIRS, PAIR_SHA), (release.VOLUME, release.VOL_SHA),
               (panel.ORIGINAL, panel.DIGEST), (h.verify.FILE, h.verify.DIGEST),
               (h.SOURCE, h.SHA), (release.prior.SECOND_FILE, release.prior.SECOND_SHA),
               (edge.receipts.SOURCE, edge.receipts.SHA)]
    identity, paired, volume, earlier, scan, first, frontier, v5 = [m.p.archive(*s) for s in sources]
    result = {k: volume[k] for k in ("windows", "versions", "risk", "costs", "runtime", "locked")}
    for archive in (identity, paired, earlier, first, frontier, v5):
        assert all(result[k] == archive[k] for k in ("risk", "costs", "versions"))
    assert scan["reference_risk"] == result["risk"] and earlier["inherited"] == h.verify.DIGEST
    assert earlier["runtime"] == scan["runtime"] == result["runtime"]
    assert earlier["windows"] == identity["windows"] == paired["windows"] == volume["windows"]
    assert frontier["locked"] == result["locked"] == first["locked"]
    keys = [first["reference"], first["locked"], *first["hindsight"]]
    assert len(set(keys)) == 8 and keys[0] == edge.V5 and keys[2:] == frontier["hindsight"]
    code = {p.name: m.o.sha(p) for p in map(Path, (__file__, m.__file__, m.c.__file__, h.__file__, panel.__file__,
                                                   edge.__file__, release.__file__, release.prior.cover.__file__))}
    result.update(inputs=list(dict.fromkeys([*volume["inputs"], *(v for _, v in sources)])), sources=code,
                  keys=keys, periods={}, max_dd=m.src.MAX_DD, target=m.TARGET)
    books = {**earlier["periods"], **scan["periods"]}
    for n in h.NAMES:
        pairs = paired["periods"][n]["rows"]
        entries = volume["selection"][n]["entries"]
        records = identities(identity["periods"][n]["calendar"], entries, pairs)
        missing = sorted(records.keys()-pairs.keys())
        timing = Counter(sum(at < v["time"]-m.o.FIVE for at in v["controls"])
                         for v in records.values() if v["controls"])
        certified = earlier["folds"][n]["key"] if n in earlier["folds"] else None
        output = dict(records=records, missing=missing, timing=timing, paid=sum(records[k]["payer"] for k in missing),
                      comparison=compare_panel(books[n]), historical_key=certified, accounts={})
        if certified:
            assert all(books[n][c][certified] == earlier["folds"][n]["outcomes"][c] for c in h.CLOCKS)
        for key in keys:
            if n == h.prior.NAME:
                accounts = {l: first["accounts"][l][key] for l in h.CLOCKS}
            elif key == edge.V5:
                accounts = {l: v5["periods"][n][l][key]["base"] for l in h.CLOCKS}
            else:
                accounts = {l: frontier["periods"][n][l]["accounts"][key]["base"] for l in h.CLOCKS}
            output["accounts"][key] = detail(records, books[n], accounts, key)
        result["periods"][n] = output
        print(n, len(records), len(missing), output["paid"], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

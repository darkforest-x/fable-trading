"""Check frozen joint-screen admissions and their native execution evidence.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_joint_fills <directory>
Only observe actual archived fill sizes. No replacement price, order, balance
or decision is derived from a subsequent high, low or minute.
"""
from math import fsum, isclose
from pathlib import Path
import sys

from . import mac_v6_joint_grid as grid
from . import mac_v6_release_gap as release

m, h = grid.m, grid.h
maker, minute = release.maker, release.prior
gap = maker.gap
SOURCE = m.p.ROOT/"exp-spike-mac-v6-joint-grid-okx26-20261220-v1"/"okx26-mac-v6-joint-grid.json.gz"
SHA = "a79fbf95e7eaa6b4df5aa4d7d918d0631406159173a423a088734d6f79db0f54"


def ordered(raw, name, label, key):
    book = raw["periods"][name][label][key]
    proof = raw["verified"][name][label][key]
    assert not book["insolvent"]
    if proof["cached"]:
        return book["orders"]
    assert grid.panel.digest(proof["orders"]) == book["fills_sha"]
    return proof["orders"]


def protected(info, evidence):
    """An ETH case requires the original same-bar TP1 and exact recorded sibling exit."""
    a, b = info["legs"]
    return (info["symbol"] == evidence["symbol"] and info["side"] == evidence["side"]
            and a["reason"] == 4 and b["reason"] == 5 and a["time"] == b["time"] == evidence["time"]
            and [a["target"], b["target"]] == evidence["targets"] and b["fill"] == evidence["protected_fill"])


def conflict(archive):
    item, = [x for x in archive["events"] if x["grade"] == "registered_1m" and x["status"] == "only_before"]
    proof = item["evidence"]
    assert proof["symbol"] == minute.ETH
    times = range(proof["time"]-minute.FIVE, proof["time"], minute.MINUTE)
    fine = {t: item["fine"][str(t)] for t in times}
    assert minute.aggregate(list(fine.values())) == proof["bar"]
    assert minute.order(proof, fine, minute.MINUTE)["status"] == item["status"]
    return proof, {(f["name"], f["label"], f["event"]) for f in item["members"]}


def check_entry(info, recorded, ticket):
    """Link the original close and both levels before comparing price availability."""
    assert info["entry"] == recorded["price"] and ticket["time"] == recorded["quote"]
    assert (ticket["model"], ticket["score"], info["symbol"], info["side"]) == tuple(
        recorded["row"][k] for k in ("model", "score", "symbol", "side"))
    digits = 10 if info["symbol"] == "PEPE-USDT-SWAP" else 7
    price = info["entry"]
    assert [ticket["stop"], *ticket["targets"]] == [round(x*price/price, digits) for x in recorded["levels"]]


def exposure(orders, stats, records, lookup):
    fills = []
    for row in orders:
        amount = row["risk"]*lookup[row["event"]]["net_r"]
        assert "net" not in row or isclose(row["net"], amount, abs_tol=1.e-6)
        fills.append(dict(row, net=amount))
    assert isclose(fsum(t["net"] for t in fills)+m.c.CAPITAL, stats["end"], abs_tol=1.e-6)
    assert sum(t["net"] > 0 for t in fills) == stats["win"]
    balance = maker.exposure(dict(stats, orders=fills), lookup, records)
    seen = {t["event"]: records[t["event"]]["next"] for t in fills}
    impact = gap.weight(seen, fills)
    assert isclose(impact["turnover"], balance["entry"])
    assert isclose((balance["entry"]+balance["exits"]-balance["maker_amount"])*m.c.SLIP,
                   stats["components"]["friction"], abs_tol=1.e-6)
    missing, conflicts, sizes = {}, {}, {}
    for v in fills:
        k = v["event"]
        x = records[k]
        sizes[k] = v["units"]*x["entry"]
        if x["next"]["entire_bar"]:
            assert x["next"]["outside"]
            missing[k] = sizes[k]
        if x["conflict"]:
            conflicts[k] = .5*v["units"]*x["legs"][1]["fill"]
    affected = [k for k, r in seen.items() if r["outside"]]
    assert isclose(impact["outside"], fsum(sizes[k] for k in affected))
    return dict(entry=impact, gaps=affected, entire=missing, conflicts=conflicts, legs=balance,
                maximum_nominal=stats["maximum_nominal"], end=stats["end"], max_dd=stats["max_dd"])


def main(root):
    target = root/"okx26-mac-v6-joint-fills.json.gz"
    if target.exists():
        raise FileExistsError(target)
    raw = m.p.archive(SOURCE, SHA)
    old = m.p.archive(release.SOURCE, release.SHA)
    native = m.p.archive(gap.PREFIX, gap.DIGEST)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == raw[k] == old[k] == daily[k] for k in ("risk", "versions", "costs"))
    assert native["window"] == raw["windows"]["recent"]
    proof, members = conflict(old)
    locks = {n: v["key"] for n, v in raw["folds"].items()}
    passed = raw["changes"]["recent"]["all"]["passed"]
    keys = list(dict.fromkeys([*raw["reused"], *locks.values(), *passed]))
    assert set(passed) == raw["blockers"].keys() and all(keys)
    sources = dict(raw["sources"])
    for f in map(Path, (__file__, grid.__file__, release.__file__, minute.__file__, maker.__file__,
                        gap.__file__, m.c.__file__, h.prior.source.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update(sources=sources, windows=raw["windows"], keys=keys, retrospective=passed, locks=locks,
                  inputs=list(dict.fromkeys([*raw["inputs"], SHA, release.SHA, gap.DIGEST, m.policy.weeks.SHA])),
                  stress_bars=raw["stress_bars"], minute=proof)
    for n in h.NAMES:
        if n == h.prior.NAME:
            _, (book, market, times, _, _) = h.prior.source.earlier()
        else:
            original, _, broad, market, times = start(n)
            book = m.policy.weeks.recover(original, broad, daily["periods"][n]["added"])
        assert [times[288], times[-1]] == raw["windows"][n]
        frames = gap.read_ranges(market, times, raw["stress_bars"][n])
        out = result["periods"][n] = {}
        for label, tickets in m.chain.cc.groups(book["tickets"]):
            lookup = {v["event"]: v for v in tickets}
            assert len(lookup) == len(tickets)
            accounts = {k: ordered(raw, n, label, k) for k in keys}
            records = {}
            for k in sorted({v["event"] for orders in accounts.values() for v in orders}):
                t = lookup[k]
                info = maker.inspect(t, frames, times)
                if n == "recent" and label == "all":
                    check_entry(info, native["proof"][k], t)
                    assert times[t["end_i"]] == native["proof"][k]["expires"]
                match = protected(info, proof)
                if (n, label, k) in members:
                    assert match
                if match:
                    first, prices = frames[t["symbol"]]
                    assert prices[t["last"]-first].tolist() == proof["bar"]
                    assert t["stop"] == proof["original"]
                records[k] = dict(info, model=t["model"], next=gap.observed(t, frames, times), conflict=match)
            results = {k: exposure(v, raw["periods"][n][label][k], records, lookup) for k, v in accounts.items()}
            out[label] = dict(records=records, accounts=results)
        print(n, len(out["all"]["records"]), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

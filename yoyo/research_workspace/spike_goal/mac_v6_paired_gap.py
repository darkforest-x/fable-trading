"""Reconcile matched signal and shifted-control PnL without changing any fill.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_paired_gap <directory>
Random clocks inherit source labels. They are diagnostics, never live alternatives.
All values come from already registered native receipts and funded accounts.
"""
from math import fsum, isclose
from pathlib import Path
import sys
import tempfile

import numpy as np

from . import mac_v6_prior_grid as grid_study
from . import mac_v6_second_cover as cover

m = grid_study.m
SOURCE = m.p.ROOT/"exp-spike-mac-v6-second-cover-okx26-20261220-v1"/"okx26-mac-v6-second-cover.json.gz"
SHA = "7cc7bfdee8b04e5fb3d5adb7794e70aa2420e76339d4b711b64953bbfb3833dd"
LABELS = cover.CLOCKS[1:]


def compare_pair(a, b, clocks):
    """Check the registered symbol, local clock, trailing RV bucket, span and scaled levels."""
    same = ("event", "symbol", "side", "model", "matches")
    assert all(a[k] == b[k] for k in same) and a["matches"] == 2
    assert a["draw"] == 0 and b["draw"] in (1, 2)
    i, j = a["i"], b["i"]
    span = a["end_i"]-i
    assert 0 < span == b["end_i"]-j and span < abs(j-i) <= 8640
    assert np.array_equal(clocks[i], clocks[j]) and clocks[i, 2] >= 0
    assert b["time"]-a["time"] == (j-i)*m.o.FIVE
    ratio = b["price"]/a["price"]
    tick = 1.e-10 if a["symbol"] == "PEPE-USDT-SWAP" else 1.e-7
    # Both observed and shifted barriers were independently rounded from raw levels.
    delta = []
    assert len(a["targets"]) == len(b["targets"]) == 2
    for x, y in zip([a["stop"], *a["targets"]], [b["stop"], *b["targets"]]):
        assert (x is None) == (y is None)
        if x is not None:
            delta.append(abs(y-ratio*x)/(tick*(1+ratio)))
    assert max(delta) <= .5001, (a["event"], delta)
    return dict(shift=j-i, max_rounding=max(delta), before_source=b["time"] < a["time"]-m.o.FIVE)


def native(t, market, grid):
    """Independent reconciliation of the two archived half legs in original stop units."""
    prices, rates = market[t["symbol"]]
    i = t["i"]
    assert t["time"] == grid[i] and t["price"] == prices[i] and len(t["legs"]) == 2
    for leg in t["legs"]:
        j = leg["j"]
        assert i < j <= t["end_i"] and grid[i] < leg["exit_time"] <= grid[j]
        exit_fee = m.c.MAKER if leg["reason"] == 4 else m.c.TAKER
        fees = (m.c.TAKER*t["price"] + exit_fee*leg["exit_price"])/t["risk"]
        friction = m.c.SLIP*(t["price"]+leg["exit_price"]*(leg["reason"] != 4))/t["risk"]
        ids = np.flatnonzero((grid[i+1:j+1] <= leg["exit_time"]) & (rates[i+1:j+1] != 0))+i+1
        funding = t["side"]*float(np.dot(prices[ids], rates[ids]))/t["risk"]
        assert abs(leg["fees"]-fees) < 1.e-5 and abs(leg["friction"]-friction) < 1.e-8
        assert abs(leg["funding"]-funding) < 1.e-8
    parts = {k: .5*fsum(x[k] for x in t["legs"]) for k in m.src.FIELDS}
    assert abs(parts["gross"]-parts["fees"]-parts["funding"]-parts["friction"]-parts["net"]) < 1.e-7
    assert abs(parts["net"]-t["net_r"]) < 1.e-9
    return dict(i=i, time=t["time"], **parts)


def reconcile(account, rows, label):
    amounts = {}
    for order in account["orders"]:
        k = order["event"]
        t = rows[k][label]
        assert t["i"] == order["i"] and rows[k]["payer"] and k not in amounts
        assert isclose(t["net"]*order["risk"], order["net"], abs_tol=1.e-7)
        amounts[k] = order["risk"]
    assert len(amounts) == account["trades"]
    for field in m.src.FIELDS:
        total = fsum(v*rows[k][label][field] for k, v in amounts.items())
        assert isclose(total, account["components"][field], abs_tol=1.e-6)
    return amounts


def split(rows, x, y, other):
    """Control minus matched. Attribute common receipts symmetrically in stop-risk dollars."""
    effects = {}
    for k in sorted(x.keys() | y.keys()):
        a, b = rows[k]["matched"], rows[k][other]
        effect = dict(unit=0., size=0., matched_only=0., control_only=0.)
        if k in x and k in y:
            effect["unit"] = (b["net"]-a["net"])*(y[k]+x[k])*.5
            effect["size"] = (b["net"]+a["net"])*(y[k]-x[k])*.5
        elif k in x:
            effect["matched_only"] = -x[k]*a["net"]
        else:
            effect["control_only"] = y[k]*b["net"]
        diff = b["net"]*y.get(k, 0.)-a["net"]*x.get(k, 0.)
        assert isclose(fsum(effect.values()), diff, abs_tol=1.e-7)
        effects[k] = dict(effect, gap=diff)
    totals = {k: fsum(r[k] for r in effects.values()) for k in
              ("unit", "size", "matched_only", "control_only", "gap")}
    before = [k for k in y if rows[k][other]["before_source"]]
    return dict(common=len(x.keys() & y.keys()), only_matched=len(x.keys()-y.keys()),
                only_control=len(y.keys()-x.keys()), before=len(before),
                before_net=fsum(rows[k][other]["net"]*y[k] for k in before),
                effects=effects, **totals)


def summarize(rows, ledgers):
    output = {}
    for key in cover.KEYS:
        by_label = {label: ledgers[label][key] for label in LABELS}
        risks = {label: reconcile(a, rows, label) for label, a in by_label.items()}
        differences = {}
        for other in LABELS[1:]:
            diff = split(rows, risks["matched"], risks[other], other)
            assert isclose(diff["gap"], by_label[other]["end"]-by_label["matched"]["end"], abs_tol=1.e-6)
            differences[other] = diff
        output[key] = dict(risks=risks, differences=differences,
                           accounts={label: {k: a[k] for k in ("trades", "win", "end", "max_dd", "components")}
                                     for label, a in by_label.items()})
    return output


def audit(book, market, grid, proof, allowed, ledgers):
    groups = dict(m.chain.cc.groups([t for t in book["tickets"] if t["event"] in allowed]))
    grid_study.prior.early.paired(groups)
    payer = m.policy.shadow.labels(book, proof)
    idx = {label: {v["event"]: v for v in groups[label]} for label in LABELS}
    assert all(len(idx[label]) == len(groups[label]) for label in LABELS)
    clocks = {s: m.c.clock(grid, prices) for s, (prices, _) in market.items()}
    rows = {}
    for k, t in idx["matched"].items():
        clock = clocks[t["symbol"]]
        assert idx["random1"][k]["i"] != idx["random2"][k]["i"]
        row = {name: t[name] for name in ("symbol", "model", "side")}
        row.update(signal=proof[k]["signal"], payer=k in payer, span=t["end_i"]-t["i"],
                   clock=clock[t["i"]].tolist(), matched=native(t, market, grid))
        for draw, label in enumerate(LABELS[1:], 1):
            other = idx[label][k]
            assert other["draw"] == draw
            row[label] = dict(native(other, market, grid), **compare_pair(t, other, clock))
        rows[k] = row
    sample = [r for r in rows.values() if r["payer"]]
    unit = {label: dict(n=len(sample), wins=sum(r[label]["net"] > 0 for r in sample),
                        **{k: fsum(r[label][k] for r in sample) for k in m.src.FIELDS}) for label in LABELS}
    return dict(original=len(groups["all"]), paired=len(rows), eligible=len(sample), unit=unit,
                rows=rows, settings=summarize(rows, ledgers))


def main(root):
    target = root/"okx26-mac-v6-paired-gap.json.gz"
    if target.exists():
        raise FileExistsError(target)
    earlier = m.p.archive(grid_study.SOURCE, grid_study.SHA)
    old = m.p.archive(SOURCE, SHA)
    base = m.frozen.extra.frozen
    ref = m.p.archive(base.SOURCE, base.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    fixed = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(earlier[k] == old[k] == result[k] for k in ("risk", "versions", "costs"))
    assert tuple(old["keys"]) == cover.KEYS and result["costs"] == [m.c.MAKER, m.c.TAKER, m.c.SLIP]
    files = [Path(f) for f in (__file__, m.c.__file__, m.rule.clock.__file__, m.policy.shadow.__file__,
                               grid_study.prior.source.__file__, cover.__file__, m.rule.clock.RULE)]
    assert old["sources"]["capital.py"] == m.o.sha(Path(m.c.__file__))
    result.update(windows={**earlier["windows"], **old["windows"]}, keys=cover.KEYS,
                  sources={p.name: m.o.sha(p) for p in files},
                  inputs=list(dict.fromkeys([*old["inputs"], SHA, grid_study.SHA, m.rule.clock.SHA,
                                              base.SHA, m.policy.weeks.SHA])))
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp:
        obs = m.rule.clock.build(Path(tmp))
        for name in grid_study.NAMES:
            if name == grid_study.prior.NAME:
                _, (book, market, grid, previous, _) = grid_study.prior.source.earlier()
                proof = previous["proof"]
                assert proof == earlier["proof"]
                ledgers = earlier["accounts"]
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
                proof = ref["periods"][name]["proof"]
                ledgers = {c: {k: v["base"] for k, v in old["periods"][name][c].items()} for c in LABELS}
            decisions = m.rule.clock.select(proof, closed, obs)
            active = {k for k, item in decisions.items() if item["allowed"]}
            info = audit(book, market, grid, proof, active, ledgers)
            result["periods"][name] = info
            print(name, info["paired"], info["eligible"], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

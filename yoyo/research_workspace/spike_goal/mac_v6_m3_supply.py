"""Reconcile original and M3-supplemented Mac opportunity supply on six books.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_m3_supply <directory>
No standalone M3 trade. The last closed M15 state can invite a native contract.
The hindsight search runs after chronological allocations and cannot route quotes.
"""
import gzip
import json
from math import fsum
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_m3_release as gate
from . import mac_v6_paired_gap as ledgers
from . import mac_v6_prior_frontier as bound

m, search, week = bound.m, bound.search, bound.week
history, watch, cloud = bound.history, gate.watch, gate.cloud
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_m3_supply"
SOURCE = m.p.ROOT/"exp-spike-mac-v6-prior-frontier-okx26-20261220-v1"/"okx26-mac-v6-prior-frontier.json.gz"
SHA = "a7456c92f1a02536c03c6163471b345c2d208b8dc1384de77bd551423c97d46f"
LOCKED = "4/8@2x7"


def earliest(folder):
    """The first half has its own registered weekly packets and settlement ticks."""
    early, audit = watch.early, watch.source.audit
    _, broad, market, grid, rates, _ = early.load()
    _, (base, _, ref_grid, ref, _) = watch.source.earlier()
    assert np.array_equal(grid, ref_grid)
    raw = m.p.archive(early.rec.SOURCE, audit.CONTEXT)
    packets = {b["feed_sha"]: b for b in raw["peers"]["batches"]}
    feed = dict(packets=packets, windows={early.rec.NAME: {b["week"]: k for k, b in packets.items()}})
    events = audit.funds.timeline(broad["tickets"], market, grid, rates, int(grid[288]))
    facts = audit.funds.replay(events, audit.funds.build(folder))
    gates = {k: audit.payer.project(v) for k, v in facts.items()}
    assert cloud.old.invoke(audit.payer.build(folder), list(gates.values())) == [v["keep"] for v in gates.values()]
    return base, broad, market, grid, ref["proof"], gates, feed


def additions(proof, labels, added):
    """Join native additions by their source ID and original signal, never by exit."""
    mapped = {}
    for key in sorted(added):
        assert key.startswith(watch.PREFIX)
        parent = key[len(watch.PREFIX):]
        v, row = proof[parent], labels[parent]
        assert v["keep"] and v["vote"] in ("+", "-")
        assert v["ready"] < v["clock"] <= v["signal"] < v["clock"]+gate.Q
        assert (v["clock"]-v["ready"]) % gate.Q == 0
        assert (v["direction"], v["signal"], v["symbol"]) == (row["side"], row["signal"], row["symbol"])
        assert v["vote"] == ("+" if row["side"] == 1 else "-")
        assert row["settlement"] < v["signal"]
        mapped[key] = row
    return mapped


def prepare(folder, name, inputs, reference, obs, exe, closed, expected):
    base, broad, market, grid, labels, gates, feed = inputs
    assert m.ranges((None, None, None, market, grid), folder, name) == expected
    m.policy.shadow.labels(base, labels)
    m.policy.shadow.labels(broad, gates)
    evidence = watch.signals(name, broad, market, grid, feed, exe)
    assert evidence == reference["proof"]
    ids = {k for k, q in evidence.items() if q["keep"]}
    full, route = watch.source.audit.append(base, broad, ids, watch.PREFIX)
    assert route == reference["selection"]
    added = set(route["added"])
    extra = additions(evidence, gates, added)
    assert not (added & labels.keys()) and sum(v["keep"] for v in extra.values()) == reference["paid_additions"]
    labels = {**labels, **extra}
    eligible = m.policy.shadow.labels(full, labels)
    choices = m.rule.clock.select(labels, closed, obs)
    kept = {k for k, v in choices.items() if v["allowed"]}
    selected = m.rule.source.pc.subset(full, kept)
    alt = {m.chain.cap.key(t): t for t in selected["alternative"]}
    groups = dict(m.chain.cc.groups(selected["tickets"]))
    history.prior.early.paired(groups)
    history.prior.early.paired({c: [t for t in ts if t["event"] in eligible] for c, ts in groups.items()})
    output, arrays, changed = {}, dict(grid=grid), {}
    for label, items in groups.items():
        rows, arrays[label] = m.src.pack_rows(items, eligible, market, grid)
        adverse = m.chain.cap.downside(items, alt)
        assert len(adverse) == len(items)
        changed[label] = [a["event"] for a, b in zip(items, adverse) if a is not b]
        legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                 release=[leg["j"] for leg in t["legs"]]) for t in items}
        output[label] = dict(rows=rows, legs=legs)
        if changed[label]:
            output[label]["adverse"], arrays[label+"_adverse"] = m.src.pack_rows(adverse, eligible, market, grid)
    np.savez(folder/f"{name}.npz", **arrays)
    (folder/f"{name}.gz").write_bytes(m.c.pack(output))
    return dict(checked=len(evidence), invited=len(ids), route=route, changed=changed, ranked=len(kept),
                eligible=len(eligible & kept), added_ranked=len(added & kept), added_paid=len(added & kept & eligible),
                proof={k: dict(funding=extra[k], choice=choices[k], m3=evidence[k[len(watch.PREFIX):]])
                       for k in sorted(added)})


def extract(rows, orders):
    """The enlarged opportunity set must retain the old path in its original order."""
    ordered = [v["event"] for v in orders]
    keys = set(ordered)
    retained = [r for r in rows if r["event"] in keys]
    assert [t["event"] for t in retained] == ordered and all(t["payer"] for t in retained)
    return retained


def direct(row, added):
    values = [t["net"] for t in row["orders"] if t["event"] in added]
    return dict(n=len(values), wins=sum(x > 0 for x in values), net=fsum(values))


def compare(folder, inputs, tape, grid, bars, ref, old, adverse):
    import pandas as pd
    import vectorbt as vbt

    rows, legs = inputs["rows"], inputs["legs"]
    added = {k for k in legs if k.startswith(watch.PREFIX)}
    core = [r for r in rows if r["event"] not in added]
    paths = []

    def run(items, check=None):
        nav, orders, result = week.account(items, tape, grid, LOCKED, legs, bars)
        assert not result["insolvent"]
        if check is not None:
            week.check_full(result, check, check["orders"])
        else:
            result["audit"] = m.audit(items, tape, grid, "2x7", orders, folder/"risk", folder/"seat", "4/8")
            result["passed"] = week.qualified(result)
            result["stress_passed"] = week.qualified(result, stress=True)
            result["direct"] = direct(result, added)
        paths.append((result, nav))
        return result

    baseline = run(core, ref)
    actual = run(rows)
    delta = week.prior.movement(baseline, actual)
    pressure = actual
    if adverse is not None:
        nav, _, pressure = week.account(inputs["adverse"], adverse, grid, LOCKED, None, None)
        paths.append((pressure, nav))
    prior = run(extract(core, old["orders"]), old)
    eligible = [r for r in rows if r["payer"]]
    best, proof = search.optimize(eligible, tape, 7, "4/8")
    bounded = run([eligible[j] for j in best[2]])
    bound.certify(paths[-1][1], bounded, best, eligible)
    for other in (prior, baseline, actual):
        assert other["max_dd"] >= search.LIMIT or other["end"] <= bounded["end"]+1.e-6
    frame = pd.DataFrame({i: nav for i, (_, nav) in enumerate(paths)})
    ret = frame.vbt.to_returns().vbt.returns(freq="5min")
    np.testing.assert_allclose(ret.total()+1, [g["end"]/m.c.CAPITAL for g, _ in paths], rtol=1.e-9, atol=1.e-9)
    np.testing.assert_allclose(-ret.max_drawdown(), [g["max_dd"] for g, _ in paths], rtol=0, atol=1.e-8)
    return dict(base_end=baseline["end"], base_dd=baseline["max_dd"], previous_bound=prior["end"],
                chronological=actual, delta=delta, before=len(core), ranked=len(rows), eligible=len(eligible),
                pressure={k: pressure[k] for k in ("trades", "end", "max_dd")}, verified=len(paths),
                hindsight=bounded, search=proof)


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    first = m.p.archive(history.SOURCE, history.SHA)
    earlier = m.p.archive(SOURCE, SHA)
    old = m.p.archive(ledgers.SOURCE, ledgers.SHA)
    ceilings = m.p.archive(bound.calendar.SOURCE, bound.calendar.SHA)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert first["runtime"] == earlier["runtime"] == old["runtime"] == ceilings["runtime"] == runtime
    assert first["locked"] == earlier["locked"] == ceilings["locked"] == LOCKED
    results = {}
    for name in history.NAMES:
        inputs = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
        with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as file:
            bars = dict(file)
        output = results[name] = {}
        with np.load(folder/f"{name}.npz", allow_pickle=False) as tapes:
            for label in history.CLOCKS:
                if name == history.prior.NAME:
                    ref = first["accounts"][label][LOCKED]
                    known = earlier["periods"][name][label]["payer"][LOCKED]
                else:
                    ref = old["periods"][name][label][LOCKED]["base"]
                    known = ceilings["periods"][name][label]["accounts"][LOCKED]
                output[label] = compare(folder, inputs[label], tapes[label], tapes["grid"], bars, ref,
                                        known["bounded"], tapes.get(label+"_adverse"))
                result = output[label]
                print(name, label, result["search"]["evaluated"], round(result["chronological"]["end"], 2),
                      round(result["hindsight"]["end"], 2), flush=True)
    (folder/"output.gz").write_bytes(m.c.pack(dict(runtime=runtime, periods=results)))


def main(root):
    target = root/"okx26-mac-v6-m3-supply.json.gz"
    if target.exists():
        raise FileExistsError(target)
    reference = m.p.archive(gate.archive.SOURCE, gate.archive.SHA)
    first = m.p.archive(history.SOURCE, history.SHA)
    old = m.p.archive(ledgers.SOURCE, ledgers.SHA)
    fixed = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    base = m.p.archive(m.frozen.extra.frozen.SOURCE, m.frozen.extra.frozen.SHA)
    gates = m.p.archive(m.policy.shadow.SOURCE, m.policy.shadow.SHA)
    feed = m.p.archive(cloud.old.old.BASE/"okx26-peer-cloud.json.gz", cloud.old.old.VOTES)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert feed["native"]["engines"] == cloud.pace.radar.ENGINES
    assert all(all(result[k] == x[k] for k in ("versions", "risk", "costs"))
               for x in (first, old, reference, fixed, daily, base, gates))
    assert reference["windows"] == {**first["windows"], **old["windows"]}
    sources = dict(first["sources"])
    for file in map(Path, (watch.__file__, cloud.__file__, cloud.RULE, watch.source.audit.__file__,
                           m.c.__file__, m.__file__, m.src.__file__, m.RULE, m.rule.clock.RULE)):
        assert {**reference["sources"], **sources}[file.name] == m.o.sha(file)
    for file in map(Path, (__file__, bound.__file__, week.__file__, search.__file__, watch.source.audit.funds.__file__,
                           watch.source.audit.payer.__file__, watch.source.audit.funds.RULE, watch.source.audit.payer.RULE)):
        sources[file.name] = m.o.sha(file)
    result.update(sources={**reference["sources"], **sources}, windows=reference["windows"], locked=LOCKED,
                  inputs=list(dict.fromkeys([*reference["inputs"], gate.archive.SHA, history.SHA, SHA, ledgers.SHA,
                                             bound.calendar.SHA, m.rule.clock.SHA, m.frozen.extra.frozen.SHA])),
                  stress_bars={history.prior.NAME: first["stress_bars"], **old["stress_bars"]}, invitations={},
                  max_dd=search.LIMIT, target=m.TARGET, swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        obs, exe = m.rule.clock.build(folder), cloud.build(folder)
        for name in history.NAMES:
            if name == history.prior.NAME:
                inputs = earliest(folder)
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
                inputs = book, broad, market, grid, base["periods"][name]["proof"], gates["periods"][name]["full"]["proof"], feed
            invite = prepare(folder, name, inputs, reference["periods"][name], obs, exe,
                             closed, result["stress_bars"][name])
            result["invitations"][name] = invite
            print(name, invite["ranked"], invite["eligible"], flush=True)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

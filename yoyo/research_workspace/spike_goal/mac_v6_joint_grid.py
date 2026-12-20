"""Scan the equal-budget Mac panel under one pairwise historical stress screen.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_joint_grid <directory>
An actual risk allocation is required for a plan to block other coins.
Each VectorBT column consumes its own sizing notifications in admission order.
"""
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_joint_stop as screen
from . import mac_v6_opposite_grid as earlier

m, h, week = screen.m, screen.h, screen.week
warm, panel, shared = earlier.warm, earlier.panel, earlier.shared
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_joint_grid"
SOURCE = m.p.ROOT/"exp-spike-mac-v6-joint-stop-okx26-20261220-v1"/"okx26-mac-v6-joint-stop.json.gz"
SHA = "3f3ced9461fd30324882178fcaa11eb658be8fb83dc427a931a9977b7c3b05d8"


def possible(events):
    """Join all possibly simultaneous payers without presupposing an account's seats."""
    opened = {}
    for e in events:
        k, s = e["event"], e["symbol"]
        if not e["kind"]:
            opened.pop(k, None)
        elif e["payer"]:
            assert k not in opened
            for prior, symbol in opened.items():
                if s != symbol:
                    yield prior, k, e["time"]
            opened[k] = s


def pairs(rows, bars, grid, exe):
    terms = {r["event"]: {k: r[k] for k in ("symbol", "i", "price", "stop", "side")} for r in rows}
    events = week.prior.stream(rows)
    assert list(terms) == [e["event"] for e in events if e["kind"]]
    output, packets, witnesses = {}, [], []
    for a, b, i in possible(events):
        selected = {k: terms[k] for k in (a, b)}
        prices = {r["symbol"]: bars[r["symbol"]][:i+1, 2] for r in selected.values()}
        test, data = screen.observe(selected, prices, grid[:i+1], a, b)
        output.setdefault(b, {})[a] = test
        packets.append(data)
        witnesses.append([(t-test["time"])//m.o.FIVE+288 for t in test["endpoints"]])
    native = json.loads(subprocess.check_output([exe], input=json.dumps(packets).encode()))
    assert native == witnesses
    return output


def conflicts(table):
    return {k: {p for p, t in peers.items() if not t["keep"]} for k, peers in table.items()}


def requests(events, index, blocked, slots, feedback, decisions):
    """Yield one bid and read its allocation before the next bid, even on a tie."""
    seats, funded = {}, set()
    for e in events:
        k, s = e["event"], e["symbol"]
        if not e["kind"]:
            if seats.get(s) == k:
                del seats[s]
                funded.discard(k)
            continue
        r = index[k]
        if s in seats:
            status = "symbol"
        elif slots and len(seats) >= slots:
            status = "capacity"
        elif not e["payer"]:
            status = "virtual"
        elif not funded.isdisjoint(blocked.get(k, ())):
            decisions[k] = "filtered"
            continue
        else:
            status = "request"
        before = len(feedback)
        yield r
        if status == "request":
            assert len(feedback) == before+1
            status = "funded" if feedback[-1][1] else "budget"
            if status == "funded":
                funded.add(k)
        else:
            assert len(feedback) == before
        if status in ("funded", "virtual"):
            seats[s] = k
        decisions[k] = status


def allocate(events, index, blocked, tape, grid, slots, scale, fraction):
    observer, decisions = [], {}
    stream = requests(events, index, blocked, slots, observer, decisions)
    nav, nominal, orders, status = m.weights(stream, tape, len(grid), slots, scale, observer, fraction)
    if nav[-1] > 0:
        assert decisions.keys() == index.keys()
    assert status == {k: v for k, v in decisions.items() if v != "filtered"}
    current = [index[k] for k in status]
    stats = m.metrics(current, nav, nominal, orders, status, slots, scale)
    stats.update(fills_sha=panel.digest(orders), decision_sha=panel.digest(decisions),
                 filtered=sum(s == "filtered" for s in decisions.values()))
    return stats, orders, current, nav, decisions


def check_cached(index, table, events, known):
    """Check the two-seat observer against archived status, peer and every price witness."""
    for old in known.values():
        decisions, feedback = {}, []
        expected = {v["event"]: v["status"] for v in old["decisions"]}
        paid = {t["event"] for t in old["orders"]}
        for r in requests(events, index, conflicts(table), 2, feedback, decisions):
            k = r["event"]
            if expected[k] in ("funded", "budget"):
                feedback.append((None, int(k in paid)))
        assert decisions == expected
        assert {k for k, s in decisions.items() if s == "funded"} == paid
        for v in old["decisions"]:
            if v["peer"]:
                assert v["test"] == table[v["event"]][v["peer"]]


def extend(rows, table, tape, grid, known):
    import pandas as pd
    import vectorbt as vbt

    events = week.prior.stream(rows)
    index = {r["event"]: r for r in rows}
    check_cached(index, table, events, known)
    blocked, stats = conflicts(table), dict(known)
    for fraction in m.EIGHTHS:
        for slots in m.src.LIMITS:
            def key(scale):
                return fraction+"@"+m.identifier(slots, scale)

            def apply(clock, value):
                scale = int(value)
                k = key(scale)
                assert k not in stats
                result, _, _, nav, _ = allocate(events, index, blocked, tape, grid, slots, scale, fraction)
                stats[k] = result
                return nav[:, None]

            columns = [s for s in m.SCALES if key(s) not in known]
            factory = vbt.IndicatorFactory(input_names=["clock"], param_names=["scale"],
                                           output_names=["balance"]).from_apply_func(apply)
            frame = factory.run(pd.Series(grid), columns).balance
            good = [s for s in columns if not stats[key(s)]["insolvent"]]
            assert list(frame.columns) == columns and list(frame.columns[(frame > 0).all(axis=0)]) == good
            if good:
                ret = frame[good].vbt.to_returns().vbt.returns(freq="5min")
                np.testing.assert_allclose(ret.total()+1, [stats[key(s)]["end"]/m.c.CAPITAL for s in good],
                                           rtol=1.e-9, atol=1.e-9)
                np.testing.assert_allclose(-ret.max_drawdown(), [stats[key(s)]["max_dd"] for s in good],
                                           rtol=0, atol=1.e-8)
    assert stats.keys() == h.grid_keys().keys()
    return stats


def evaluate(folder, name):
    import pandas as pd
    import vectorbt as vbt

    cached = m.p.archive(SOURCE, SHA)
    assert cached["runtime"] == [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    groups = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
    output, tables = {}, {}
    with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as data:
        bars = dict(data)
    with np.load(folder/f"{name}.npz", allow_pickle=False) as paths:
        for label in h.CLOCKS:
            rows = groups[label]
            known = cached["periods"][name][label]
            assert set(known) == set(cached["keys"]) and len(known) == 3
            table = tables[label] = pairs(rows, bars, paths["grid"], folder/"joint")
            output[label] = extend(rows, table, paths[label], paths["grid"], known)
            print(name, label, sum(map(len, table.values())), flush=True)
    (folder/f"{name}-results.gz").write_bytes(m.c.pack(dict(periods=output, pairs=tables)))


def verify(folder, name, keys, periods, tables):
    groups = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
    with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as data:
        bars = dict(data)
    output = {}
    with np.load(folder/f"{name}.npz", allow_pickle=False) as paths:
        grid = paths["grid"]
        for label in h.CLOCKS:
            rows, tape = groups[label], paths[label]
            events = week.prior.stream(rows)
            index = {r["event"]: r for r in rows}
            blocked = conflicts(tables[label])
            result = output[label] = {}
            for key in keys:
                ref = periods[label][key]
                if "fills_sha" not in ref:
                    result[key] = dict(cached=True, audit=ref["audit"], intrabar=ref["intrabar"])
                    continue
                if ref["insolvent"]:
                    result[key] = dict(insolvent=True)
                    continue
                slots, scale = h.grid_keys()[key]
                variant, cfg = key.split("@")
                check, fills, kept, nav, decisions = allocate(events, index, blocked, tape, grid, slots, scale, variant)
                assert check == ref
                # Recheck dynamic membership with truncated arrivals, releases, witnesses and marks.
                cut = len(grid)//2
                prefix = [e for e in events if e["time"] <= cut]
                known = {e["event"]: index[e["event"]] for e in prefix if e["kind"]}
                clips, offset, short = [], 0, {}
                for k, t in known.items():
                    i, j = t["i"], min(t["last"], cut+1)
                    short[k] = dict(t, last=j, offset=offset, pnl=None, release=None)
                    if t["payer"]:
                        piece = tape[t["offset"]:t["offset"]+min(j, cut)-i+1]
                        if j > cut:
                            piece = np.vstack([piece, np.zeros((1, 3))])
                        clips.append(piece)
                        offset += len(piece)
                early, notices = {}, []
                view = {k: peers for k, peers in blocked.items() if k in short}
                assert all(peers <= short.keys() for peers in view.values())
                stream = requests(prefix, short, view, slots, notices, early)
                balance, _, partial, _ = m.weights(stream, np.vstack(clips), cut+2, slots, scale, notices, variant)
                assert early == {k: decisions[k] for k in short}
                assert partial == [v for v in fills if v["i"] <= cut]
                np.testing.assert_allclose(balance[:cut+1], nav[:cut+1], atol=1.e-9, rtol=0)
                audit = m.audit(kept, tape, grid, cfg, fills, folder/"risk", folder/"seat", variant)
                stress = m.intrabar(nav, fills, index, bars)
                assert stress["wick_dd"] >= ref["max_dd"]-1.e-9
                result[key] = dict(cached=False, audit=audit, intrabar=stress, orders=fills, decisions=decisions)
    return output


def main(root):
    target = root/"okx26-mac-v6-joint-grid.json.gz"
    if target.exists():
        raise FileExistsError(target)
    cached = m.p.archive(SOURCE, SHA)
    coverage = m.p.archive(warm.past.SOURCE, warm.past.SHA)
    old = m.p.archive(panel.ORIGINAL, panel.DIGEST)
    scan = m.p.archive(h.verify.FILE, h.verify.DIGEST)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    base = m.frozen.extra.frozen
    ref = m.p.archive(base.SOURCE, base.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert cached["windows"] == old["windows"] == coverage["windows"]
    assert old["inherited"] == h.verify.DIGEST and cached["runtime"] == old["runtime"] == scan["runtime"]
    assert all(result[k] == cached[k] == old[k] for k in ("risk", "versions", "costs"))
    assert result["risk"] == scan["reference_risk"] and tuple(scan["slots"]) == m.src.LIMITS
    assert scan["eighths"] == m.EIGHTHS and tuple(scan["scales"]) == m.SCALES and len(h.grid_keys()) == 800
    assert old["target"] == m.TARGET and old["max_dd"] == m.src.MAX_DD
    assert cached["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    originals = {**old["periods"], **scan["periods"]}
    assert h.folds(originals, old["windows"], ref["periods"]) == old["folds"]
    assert all(h.report(originals, l) == old["hindsight"][l] for l in h.CLOCKS)
    sources = dict(cached["sources"])
    for f in map(Path, (screen.__file__, screen.RULE, screen.past.__file__, panel.__file__,
                        m.__file__, m.RULE, m.c.__file__, m.src.__file__, h.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    sources[Path(earlier.__file__).name] = m.o.sha(Path(earlier.__file__))
    sources[Path(shared.__file__).name] = m.o.sha(Path(shared.__file__))
    sources[Path(__file__).name] = m.o.sha(Path(__file__))
    result.update({k: cached[k] for k in ("windows", "runtime", "swift_version", "stress_bars")})
    result.update(sources=sources, inputs=list(dict.fromkeys([*cached["inputs"], SHA, panel.DIGEST,
                  h.verify.DIGEST, base.SHA, m.policy.weeks.SHA])), reused=cached["keys"],
                  max_dd=m.src.MAX_DD, target=m.TARGET, changes={}, verified={}, pairs={})
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=2) as pool:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        subprocess.run(["swiftc", "-O", "-parse-as-library", screen.RULE, "-o", folder/"joint"], check=True)
        jobs = {}
        for name in h.NAMES:
            if name == h.prior.NAME:
                _, (book, market, grid, _, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
            assert [grid[288], grid[-1]] == result["windows"][name]
            records = coverage["periods"][name]["records"]
            info = screen.prepare(folder, name, book, market, grid, records, cached["stress_bars"][name])
            assert info == cached["selection"][name]
            print("prepared", name, info["original"], flush=True)
            jobs[name] = pool.submit(subprocess.run, [m.src.VBT, "-m", MODULE, "--window", folder, name], check=True)
        periods = result["periods"]
        locks = {}
        for name, job in jobs.items():
            if name in h.NAMES[3:]:
                locks[name] = earlier.lock(periods, cached["windows"], name, ref["periods"])
                print("selected", name, locks[name]["key"], flush=True)
            job.result()
            outcome = json.loads(gzip.decompress((folder/f"{name}-results.gz").read_bytes()))
            result["pairs"][name] = outcome["pairs"]
            outcome = periods[name] = outcome["periods"]
            result["changes"][name] = {l: panel.difference(originals[name][l], outcome[l]) for l in h.CLOCKS}
        result["folds"] = h.folds(periods, result["windows"], ref["periods"])
        for n, choice in locks.items():
            assert all(result["folds"][n][k] == v for k, v in choice.items())
        result["hindsight"] = {label: h.report(periods, label) for label in h.CLOCKS}
        result["blockers"] = shared.blockers(periods, result["changes"]["recent"]["all"]["passed"])
        keys = earlier.audit_keys(old, result)
        print("audit", keys, flush=True)
        for name in h.NAMES:
            result["verified"][name] = verify(folder, name, keys, periods[name], result["pairs"][name])
            print("verified", name, flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--window":
        evaluate(Path(sys.argv[2]), sys.argv[3])
    else:
        main(Path(sys.argv[1]))

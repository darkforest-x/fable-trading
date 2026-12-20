"""Hindsight-only wealth ceilings for the second payer with a carried equity peak.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_second_frontier <directory>
Add --all-entries for the separately registered extension to flat-book payers.
The native loader exports signed receipts. Isolated VectorBT evaluates fixed
accounts, never an entry policy inferred from the maximizing decisions.
"""
import gzip
import json
from math import isclose, prod
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_week_influence as week

m, cover, verify = week.m, week.cover, week.verify
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_second_frontier"
CAP, LIMIT = m.c.CAPITAL, m.src.MAX_DD
REFERENCE = m.p.ROOT/"exp-spike-mac-v6-second-ceiling-okx26-20261220-v1"/"okx26-mac-v6-second-ceiling.json.gz"
DIGEST = "ed747e5c28d454d0c270ab3150fc665d71dc850dbe117a1276c2d779cd2960ec"
ALL_FILE = m.p.ROOT/"exp-spike-mac-v6-all-ceiling-okx26-20261220-v1"/"okx26-mac-v6-all-ceiling.json.gz"
ALL_SHA = "01e223770418dea0a0656769ccd75fc55a6b77858b75da6ba9fda2299004c0a3"
SECOND_FILE = m.p.ROOT/"exp-spike-mac-v6-second-frontier-okx26-20261220-v1"/"okx26-mac-v6-second-frontier.json.gz"
SECOND_SHA = "fd88cb73037a3856ed50331a60c2c8bd075ad5299a44fa8ef1c1ee693783517f"


def split(rows):
    """Retain all quotes, even initially obstructed ones. Never split within a close."""
    start, end = 0, -1
    for j, row in enumerate(rows):
        if j and row["i"] > end:
            yield start, j
            start = j
        end = max(end, row["last"])
    if rows:
        yield start, len(rows)


def profile(nav):
    """Normalize by starting wealth before the first entry cost, including the flat point."""
    assert nav[0] == CAP and np.all(nav > 0)
    return dict(end=float(nav[-1]/CAP), low=float(nav.min()/CAP), high=float(nav.max()/CAP),
                dd=m.c.drawdown(nav)[0])


def next_choices(rows, statuses, veto, *, all_entries=False):
    """A budget refusal may turn into a virtual seat, affecting subsequent admission."""
    paid_until = -1
    for i, row in enumerate(rows):
        state = statuses[row["event"]]
        concurrent = row["i"] < paid_until
        if i in veto:
            assert row["payer"] and (concurrent or all_entries) and state == "virtual"
        elif state in ("funded", "budget"):
            assert row["payer"]
            if concurrent or all_entries:
                yield i
            if state == "funded":
                paid_until = max(paid_until, row["last"])
        elif state == "virtual":
            assert not row["payer"]


def reservations(rows, denied):
    """Never remove quotes or promote non-payers when testing arbitrary vetoes."""
    return [dict(t, payer=False) if t["event"] in denied else t for t in rows]


def choices(block, tape, scale, fraction, lower, *, all_entries=False):
    """Branch on the next actual second request, then replay the rest with default permission.

    All absolute epsilon comparisons must be invariant even at the smallest
    unconstrained starting wealth inherited from earlier blocks.
    """
    offset = block[0]["i"]-1
    rows = [dict(r, i=r["i"]-offset, last=r["last"]-offset) for r in block]
    n = max(t["last"] for t in rows)+1
    pending, choices = [()], []
    assert lower > 0
    while pending:
        veto = pending.pop()
        gate = {r["event"]: i not in veto for i, r in enumerate(rows)}
        checks = []
        quotes = reservations(rows, {rows[i]["event"] for i in veto}) if all_entries else rows
        nav, _, fills, states = m.weights(quotes, tape, n, 2, scale, checks, fraction, second_eligible=gate)
        assert len(states) == len(rows) and nav.min() > 0
        for ask, risk in checks:
            if risk:
                assert .5*risk*min(1., lower) > m.src.EPS
            else:
                basis = scale*ask["equity"]
                assert (m.src.BUDGET*basis < ask["reserved"] or 3*basis < ask["nominal"])
        for i in next_choices(rows, states, veto, all_entries=all_entries):
            if not veto or i > veto[-1]:
                pending.append(veto+(i,))
        choices.append(dict(profile(nav), veto=veto, funded=len(fills),
                            budget=sum(v == "budget" for v in states.values())))
    return choices


def join(blocks, limit=LIMIT):
    """Pareto states contain terminal wealth and wealth/peak at the same flat boundary.

    With incoming ratio r, the smallest ratio to a carried peak is r*low.
    A new in-block peak is covered by the block's own maximum drawdown.
    Greater wealth and greater ratio weakly dominate for every possible suffix.
    """
    frontier = [(CAP, 1., ())]
    widths = []
    for part in blocks:
        candidates = []
        for wealth, ratio, route in frontier:
            for j, path in enumerate(part["choices"]):
                if path["dd"] >= limit or ratio*path["low"] <= 1-limit:
                    continue
                factor = path["end"]
                updated = min(ratio*factor, factor/path["high"])
                candidates.append((wealth*factor, updated, route+(j,)))
        frontier = []
        for state in sorted(candidates, key=lambda z: (-z[0], -z[1], z[2])):
            if not frontier or state[1] > frontier[-1][1]:
                frontier.append(state)
        widths.append(len(frontier))
    return (frontier[0] if frontier else None), widths


def build(rows, tape, scale, fraction, *, all_entries=False):
    blocks, lower = [], 1.
    for left, right in split(rows):
        options = choices(rows[left:right], tape, scale, fraction, lower, all_entries=all_entries)
        blocks.append(dict(left=left, right=right, choices=options))
        lower *= min(v["end"] for v in options)
    return blocks


def replay(folder, key, rows, tape, grid, legs, bars, blocks, route, *, audit, all_entries=False):
    """Verify both prefix sizing and every normalized block against a full chronological replay."""
    fraction, cfg = key.split("@")
    scale = int(cfg.split("x")[1])
    selected = [b["choices"][j] for b, j in zip(blocks, route, strict=True)]
    denied = [rows[b["left"]+v]["event"] for b, path in zip(blocks, selected) for v in path["veto"]]
    excluded = set(denied)
    if all_entries:
        assert excluded <= {t["event"] for t in rows if t["payer"]}
        rows = reservations(rows, excluded)
    gate = {t["event"]: t["event"] not in excluded for t in rows}
    nav, nominal, fills, states = m.weights(rows, tape, len(grid), 2, scale, variant=fraction, second_eligible=gate)
    actual = m.metrics(rows, nav, nominal, fills, states, 2, scale)
    assert not actual["insolvent"] and all(states[t] == "virtual" for t in denied)
    assert actual["trades"] == sum(t["funded"] for t in selected)
    assert actual["status"].get("budget", 0) == sum(t["budget"] for t in selected)
    wealth, peak, dd = CAP, CAP, 0.
    for b, path in zip(blocks, selected, strict=True):
        block = rows[b["left"]:b["right"]]
        i, z = block[0]["i"], max(r["last"] for r in block)
        assert isclose(wealth, nav[i-1], rel_tol=1e-9)
        seq = nav[i-1:z+1]/nav[i-1]*CAP
        observed = profile(seq)
        assert all(isclose(v, path[k], rel_tol=1e-9, abs_tol=1e-10) for k, v in observed.items())
        dd = max(dd, path["dd"], 1-wealth*path["low"]/peak)
        peak = max(peak, wealth*path["high"])
        wealth *= path["end"]
    assert isclose(wealth, actual["end"], rel_tol=1e-9)
    assert isclose(dd, actual["max_dd"], abs_tol=1e-10)
    lookup = {r["event"]: r for r in rows}
    actual.update(denied=denied, route=route, passed=week.qualified(actual),
                  orders=[dict(v, net=v["risk"]*lookup[v["event"]]["pnl"]["net"]) for v in fills])
    if bars is not None:
        actual["intrabar"] = m.intrabar(nav, fills, legs, bars)
        actual["stress_passed"] = week.qualified(actual, stress=True)
    if audit:
        actual["audit"] = m.audit(rows, tape, grid, cfg, fills, folder/"risk", folder/"seat",
                                   fraction, second_eligible=gate)
    return actual, nav


def compare(folder, key, rows, tape, grid, legs, bars, baseline, receipts, old, *, second=None):
    fraction, cfg = key.split("@")
    scale = int(cfg.split("x")[1])
    assert rows == sorted(rows, key=m.frozen.exact.limit.order) and cfg.startswith("2x")
    blocks = build(rows, tape, scale, fraction, all_entries=second is not None)
    best, widths = join(blocks)
    routes = dict(base=(0,)*len(blocks),
                  free=tuple(max(range(len(b["choices"])), key=lambda i: b["choices"][i]["end"]) for b in blocks))
    if best is not None:
        routes["bounded"] = best[2]
    output = dict(blocks=blocks, widths=widths, paths=prod(len(b["choices"]) for b in blocks),
                  bounded=None, samples=sum(len(b["choices"]) for b in blocks))
    cache = {}
    for label, route in routes.items():
        if route not in cache:
            cache[route] = replay(folder, key, rows, tape, grid, legs, bars, blocks, route,
                                  audit=label != "base", all_entries=second is not None)
        output[label] = cache[route][0]
    week.check_full(output["base"], baseline, receipts)
    if old:
        assert isclose(output["free"]["end"], old["upper"], rel_tol=1e-9)
    if second is not None:
        assert best and output["bounded"]["end"] >= CAP-1e-7
        for name in ("free", "bounded"):
            if second[name]:
                assert output[name]["end"]+1e-7 >= second[name]["end"]
        assert output["paths"] >= second["paths"]
    assert output["free"]["end"]+1e-7 >= output["base"]["end"]
    if best is None:
        assert output["base"]["max_dd"] >= LIMIT and output["free"]["max_dd"] >= LIMIT
    else:
        account = output["bounded"]
        assert isclose(best[0], account["end"], rel_tol=1e-9) and account["max_dd"] < LIMIT
        assert account["end"] <= output["free"]["end"]+1e-7
        for label in ("base", "free"):
            other = output[label]
            assert other["max_dd"] >= LIMIT or other["end"] <= account["end"]+1e-7
    return output, list(cache.values())


def evaluate(folder, all_entries=False):
    import pandas as pd
    import vectorbt as vbt
    scan = m.p.archive(verify.FILE, verify.DIGEST)
    prior = m.p.archive(ALL_FILE, ALL_SHA) if all_entries else m.p.archive(REFERENCE, DIGEST)
    before = m.p.archive(SECOND_FILE, SECOND_SHA) if all_entries else None
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == scan["runtime"] == prior["runtime"]
    locked = m.pick({k: scan["periods"][k] for k in m.EARLIER})
    assert locked == scan["locked"] == prior["locked"]
    hindsight = sorted(k for k, r in scan["periods"]["recent"]["all"].items() if week.qualified(r))
    assert len(hindsight) == 6 and set(hindsight) | {locked} == scan["receipts"]["recent"].keys()
    result = dict(runtime=runtime, locked=locked, hindsight=hindsight, periods={}, hindsight_only=True)
    if before:
        assert before["runtime"] == runtime and before["locked"] == locked and before["hindsight"] == hindsight
        result["all_entries"] = True

    def solve(name, label, key, rows, tape, grid, legs, bars):
        baseline = scan["periods"][name][label][key]
        receipts = scan["receipts"][name].get(key) if label == "all" else None
        previous = prior["periods"][name][label] if key == locked else None
        second = before["periods"][name][label]["accounts"][key] if before else None
        return compare(folder, key, rows, tape, grid, legs, bars, baseline, receipts, previous, second=second)

    matrix(folder, result, solve)


def matrix(folder, result, solve):
    """Check every reconstructed account on the same VectorBT clock."""
    import pandas as pd
    import vectorbt as vbt  # Register DataFrame accessors for both callers.
    locked, hindsight = result["locked"], result["hindsight"]
    for name in m.EARLIER+m.LATER:
        groups = json.loads((folder/f"{name}.json").read_bytes())
        assert groups.keys() == set(cover.CLOCKS)
        legs = json.loads(gzip.decompress((folder/f"{name}-meta.gz").read_bytes()))
        with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as data:
            bars = dict(data)
        output = result["periods"][name] = {}
        with np.load(folder/f"{name}.npz", allow_pickle=False) as data:
            for label in cover.CLOCKS:
                tape, grid = data[label], data["grid"]
                accounts, replayed = {}, []
                for key in [locked, *hindsight]:
                    accounts[key], checked = solve(name, label, key, groups[label], tape, grid, legs,
                                                   bars if label == "all" else None)
                    replayed.extend(checked)
                frame = pd.DataFrame({i: v[1] for i, v in enumerate(replayed)})
                returns = frame.vbt.to_returns().vbt.returns(freq="5min")
                np.testing.assert_allclose(returns.total()+1, [v[0]["end"]/CAP for v in replayed], rtol=1e-9)
                np.testing.assert_allclose(-returns.max_drawdown(), [v[0]["max_dd"] for v in replayed], atol=1e-9)
                output[label] = dict(accounts=accounts, verified=len(replayed))
                print(name, label, len(replayed), sum(bool(v["bounded"] and v["bounded"]["passed"])
                                                      for v in accounts.values()), flush=True)
    (folder/"out.gz").write_bytes(m.c.pack(result))


def main(root, all_entries=False):
    label = "entry" if all_entries else "second"
    target = root/f"okx26-mac-v6-{label}-frontier.json.gz"
    flags = ["--all-entries"] if all_entries else []
    inputs = [DIGEST, ALL_SHA, SECOND_SHA] if all_entries else [DIGEST]
    generate(target, MODULE, flags, inputs)


def generate(target, module, flags, inputs_sha, extra_sources=()):
    """Export immutable native receipts once per study and check the original accounts."""
    if target.exists():
        raise FileExistsError(target)
    scan = m.p.archive(verify.FILE, verify.DIGEST)
    seat = m.p.archive(m.SOURCE, m.SHA)
    original = m.p.archive(m.rule.archive.SOURCE, m.rule.archive.SHA)
    fixed = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    base = m.p.archive(m.frozen.extra.frozen.SOURCE, m.frozen.extra.frozen.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert result["risk"] == scan["reference_risk"] == seat["reference_risk"]
    assert all(result[k] == scan[k] == seat[k] for k in ("versions", "costs"))
    assert {k: tuple(v) for k, v in scan["windows"].items()} == m.chain.WINDOWS
    assert scan["max_dd"] == m.src.MAX_DD and scan["target"] == m.TARGET
    assert m.SHA in scan["inputs"]
    sources = dict(scan["sources"])
    for path in map(Path, [m.src.__file__, m.RULE, m.c.__file__, m.rule.clock.RULE]):
        assert sources[path.name] == m.o.sha(path)
    for path in map(Path, [__file__, m.__file__, week.__file__, cover.__file__, verify.__file__, *extra_sources]):
        sources[path.name] = m.o.sha(path)
    result.update(sources=sources, windows=m.chain.WINDOWS, inputs=[*scan["inputs"], verify.DIGEST, *inputs_sha],
                  max_dd=m.src.MAX_DD, target=m.TARGET, stress_bars={}, counts={},
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        obs = m.rule.clock.build(folder)
        seat_exe = m.policy.shadow.seat.build(folder)
        m.swift(folder)
        for name in m.EARLIER+m.LATER:
            inputs = start(name)
            day = daily["periods"][name]
            summary = m.src.prepare(folder, name, inputs, day, base["periods"][name]["proof"],
                                    original["periods"][name], closed, obs, seat_exe)
            assert all(v == seat["periods"][name][k] for k, v in summary.items())
            result["counts"][name] = {k: v for k, v in summary.items() if k != "reference"}
            raw, _, broad, _, _ = inputs
            book = m.policy.weeks.recover(raw, broad, day["added"])
            legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                    release=[leg["j"] for leg in t["legs"]])
                    for t in book["tickets"] if not t["draw"]}
            allowed = {t["event"] for t in json.loads((folder/f"{name}.json").read_bytes())["all"]}
            assert len(allowed) == summary["ranked"]
            result["stress_bars"][name] = m.ranges(inputs, folder, name)
            if name in m.LATER:
                assert result["stress_bars"][name] == scan["stress_bars"][name]
            (folder/f"{name}-meta.gz").write_bytes(m.c.pack(legs))
            print("verified", name, len(allowed), flush=True)
        subprocess.run([m.src.VBT, "-m", module, "--vectorbt", *flags, folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"out.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--vectorbt", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--all-entries", action="store_true")
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    (evaluate if args.vectorbt else main)(args.folder, args.all_entries)

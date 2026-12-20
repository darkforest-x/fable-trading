"""Omit one NY confirmation week at a time from the fixed Mac two-seat ledger.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_week_influence <directory>
This is a dependent historical sensitivity check, never a week selection rule.
Retain market history, earlier positions and the reference calendar. Controls
follow their source confirmation, not their shifted entry or eventual exit.
"""
import gzip
import json
from math import fsum, isclose
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_virtual_priority as prior

m, cover = prior.m, prior.cover
verify, cal = cover.verify, m.policy.weeks.cal
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_week_influence"


def qualified(result, *, stress=False):
    dd = result["intrabar"]["wick_dd"] if stress else result["max_dd"]
    return result["end"] > m.TARGET and dd < m.src.MAX_DD


def source_weeks(tickets, allowed):
    """Partition by the signal close before the native delayed quote, including boundary weeks."""
    grouped = cal.blocks(tickets)
    weeks = {w: sorted(keys & allowed) for w, keys in sorted(grouped.items())}
    assert sorted(k for ids in weeks.values() for k in ids) == sorted(allowed)
    return weeks


def influence(original, omitted, exclude):
    """Separate direct omissions, later displacement, new fills and common-position resizing."""
    direct = [v for v in original["orders"] if v["event"] in exclude]
    assert not any(v["event"] in exclude for v in omitted["orders"])
    diff = prior.movement(original, omitted)
    direct_net = fsum(t["net"] for t in direct)
    indirect = [k for k in diff["removed"] if k not in exclude]
    assert len(indirect)+len(direct) == len(diff["removed"])
    return dict(direct=[v["event"] for v in direct], direct_net=direct_net, displaced=indirect,
                displaced_net=diff["removed_net"]-direct_net, added=diff["added"],
                added_net=diff["added_net"], common_change=diff["common_change"])


def account(rows, tape, grid, key, legs, bars):
    fraction, cfg = key.split("@")
    slots, scale = map(int, cfg.split("x"))
    assert slots == 2
    nav, nominal, orders, status = m.weights(rows, tape, len(grid), slots, scale, variant=fraction)
    result = m.metrics(rows, nav, nominal, orders, status, slots, scale)
    index = {r["event"]: r for r in rows}
    if not result["insolvent"]:
        result["orders"] = [dict(o, net=o["risk"]*index[o["event"]]["pnl"]["net"]) for o in orders]
        if bars is not None:
            result["intrabar"] = m.intrabar(nav, orders, legs, bars)
            assert result["intrabar"]["wick_dd"] >= result["max_dd"]-1e-9
    return nav, orders, result


def check_full(result, baseline, receipts):
    cover.check_original(result, baseline, receipts)
    assert not baseline["insolvent"]
    if "intrabar" in baseline:
        for k, v in baseline["intrabar"].items():
            assert isclose(result["intrabar"][k], v, abs_tol=1e-7)


def compare(folder, key, weeks, rows, tape, grid, baseline, receipts, legs, bars):
    """Isolated VectorBT matrix of omissions, including the complete reference path."""
    import pandas as pd
    import vectorbt as vbt
    fraction, cfg = key.split("@")
    names = ["full", *weeks]
    stats = {}
    common = set(t["event"] for t in rows)
    assert len(common) == len(rows)

    def apply(clock, column):
        name = names[int(column)]
        assert name not in stats
        exclude = set(weeks.get(name, ())) & common
        selected = [r for r in rows if r["event"] not in exclude]
        nav, orders, row = account(selected, tape, grid, key, legs, bars)
        assert len(clock) == len(nav)
        row.update(candidates=len(selected), excluded=len(exclude), passed=qualified(row))
        if name == "full":
            check_full(row, baseline, receipts)
        elif not row["insolvent"]:
            row["influence"] = influence(stats["full"], row, exclude)
            del row["orders"]
        if not row["insolvent"]:
            if bars is not None:
                row["stress_passed"] = qualified(row, stress=True)
            row["audit"] = m.audit(selected, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction)
        stats[name] = row
        return nav[:, None]

    indicator = vbt.IndicatorFactory(input_names=["clock"], param_names=["omission"],
                                     output_names=["nav"]).from_apply_func(apply)
    frame = indicator.run(pd.Series(grid), list(range(len(names)))).nav
    assert list(stats) == names
    good = [i for i, name in enumerate(names) if not stats[name]["insolvent"]]
    assert list(frame.columns[(frame > 0).all(axis=0)]) == good
    returns = frame[good].vbt.to_returns().vbt.returns(freq="5min")
    np.testing.assert_allclose(returns.total()+1, [stats[names[i]]["end"]/m.c.CAPITAL for i in good],
                               rtol=1e-9, atol=1e-10)
    np.testing.assert_allclose(-returns.max_drawdown(), [stats[names[i]]["max_dd"] for i in good],
                               rtol=1e-9, atol=1e-10)
    assert sum(stats[w]["excluded"] for w in weeks) == len(rows)
    return stats


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt
    scan = m.p.archive(verify.FILE, verify.DIGEST)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == scan["runtime"]
    prior_halves = {k: scan["periods"][k] for k in m.EARLIER}
    locked = m.pick(prior_halves)
    assert locked == scan["locked"] == prior.ceiling.LOCKED
    hindsight = sorted(k for k, r in scan["periods"]["recent"]["all"].items() if qualified(r))
    assert len(hindsight) == 6 and set(hindsight) | {locked} == scan["receipts"]["recent"].keys()
    result = dict(runtime=runtime, locked=locked, hindsight=hindsight, periods={})
    for name in m.EARLIER+m.LATER:
        keys = [locked] + (hindsight if name == "recent" else [])
        groups = json.loads((folder/f"{name}.json").read_bytes())
        assert groups.keys() == set(cover.CLOCKS)
        info = json.loads(gzip.decompress((folder/f"{name}-meta.gz").read_bytes()))
        weeks = info["weeks"]
        with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as data:
            bars = dict(data)
        out = result["periods"][name] = dict(weeks=weeks, accounts={})
        with np.load(folder/f"{name}.npz", allow_pickle=False) as data:
            for label in cover.CLOCKS:
                tape, grid = data[label], data["grid"]
                accounts = out["accounts"][label] = {}
                for key in keys:
                    baseline = scan["periods"][name][label][key]
                    receipts = scan["receipts"][name].get(key) if label == "all" else None
                    accounts[key] = compare(folder, key, weeks, groups[label], tape, grid, baseline,
                                            receipts, info["legs"], bars if label == "all" else None)
                print(name, label, len(weeks), [sum(v[w]["passed"] for w in weeks)
                                                for v in accounts.values()], flush=True)
        for key in keys:
            for w in weeks:
                counts = [out["accounts"][k][key][w]["excluded"] for k in cover.CLOCKS]
                assert counts[0] == len(weeks[w]) and counts[0] >= counts[1] == counts[2] == counts[3]
    (folder/"out.gz").write_bytes(m.c.pack(result))


def main(root):
    target = root/"okx26-mac-v6-week-influence.json.gz"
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
    for path in map(Path, [__file__, m.__file__, cal.__file__, cover.__file__, prior.__file__, verify.__file__]):
        sources[path.name] = m.o.sha(path)
    result.update(sources=sources, windows=m.chain.WINDOWS, inputs=[*scan["inputs"], verify.DIGEST],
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
            weeks = source_weeks(book["tickets"], allowed)
            assert len(allowed) == summary["ranked"]
            result["stress_bars"][name] = m.ranges(inputs, folder, name)
            if name in m.LATER:
                assert result["stress_bars"][name] == scan["stress_bars"][name]
            (folder/f"{name}-meta.gz").write_bytes(m.c.pack(dict(weeks=weeks, legs=legs)))
            print("verified", name, len(weeks), len(allowed), flush=True)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"out.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--vectorbt"]:
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

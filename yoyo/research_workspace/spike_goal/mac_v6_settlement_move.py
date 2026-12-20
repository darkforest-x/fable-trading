"""Mac admission on two source closes, before the next M5 quote and reservation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_settlement_move <directory>
Keep the archived prior funding observation, signal calendar and payer gate.
Apply one directional condition on the source clock. Use no quote or future
settlement for admission. Reuse signed native flows and archived baselines.
"""
import gzip
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_paired_gap as pair

m, cover, history = pair.m, pair.cover, pair.grid_study
week = history.prior.week
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_settlement_move"
RULE = m.RULE.with_name("MacSettlementMove.swift")


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacSettlementMove].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.keep }))
""")
    exe = folder/"move"
    subprocess.run(["swiftc", "-O", RULE, main, "-o", exe], check=True)
    return exe


def observe(row, prices, times):
    """Compare only the M5 closes at the verified prior funding tick and signal close."""
    at, end, side = row["settlement"], row["signal"], row["side"]
    if side not in (-1, 1) or len(prices) != len(times) or end != times[-1] or not 0 <= at < end:
        raise ValueError("Invalid direction, prefix or settlement")
    i = int(times.searchsorted(at))
    if at and times[i] != at:
        raise ValueError("Settlement is not on the original clock")
    last = float(prices[-1])
    first = float(prices[i]) if at else None
    if first is not None and not (isfinite(first) and first > 0):
        first = None
    if not (isfinite(last) and last > 0):
        last = None
    keep = first is not None and last is not None and side*(last-first) > 0
    return dict(signal=end, settlement=at, side=side, reference=first, close=last, keep=keep)


def screen(proof, allowed, market, grid, exe):
    """Signal decisions use an explicitly clipped view. No fills, price targets or quote prices."""
    decisions = {}
    for k in sorted(allowed, key=lambda key: (proof[key]["signal"], key)):
        v = proof[k]
        prices, rates = market[v["symbol"]]
        i, j = map(int, grid.searchsorted([v["settlement"], v["signal"]]))
        assert i < j and grid[j] == v["signal"]
        if v["settlement"] and np.isfinite(rates[i]):
            assert rates[i] == v["rate"]
        decisions[k] = observe(v, prices[:j+1], grid[:j+1])
    packets = [{k: v for k, v in d.items() if k != "keep"} for d in decisions.values()]
    actual = json.loads(subprocess.check_output([exe], input=json.dumps(packets, allow_nan=False).encode()))
    assert actual == [v["keep"] for v in decisions.values()]
    return decisions


def prepare(folder, name, book, proof, market, grid, closed, obs, exe, expected):
    paid = m.policy.shadow.labels(book, proof)
    approved = m.rule.clock.select(proof, closed, obs)
    allowed = {k for k, v in approved.items() if v["allowed"]}
    decisions = screen(proof, allowed, market, grid, exe)
    keep = {k for k, v in decisions.items() if v["keep"]}
    assert m.ranges((None, None, None, market, grid), folder, name) == expected
    groups = dict(m.chain.cc.groups([t for t in book["tickets"] if t["event"] in allowed]))
    retained = {label: [t for t in tickets if t["event"] in keep] for label, tickets in groups.items()}
    for g in (groups, retained):
        history.prior.early.paired(g)
        history.prior.early.paired({label: [t for t in items if t["event"] in paid] for label, items in g.items()})
    alt = {m.chain.cap.key(t): t for t in book["alternative"]}
    data, tapes = {}, dict(grid=grid)
    for label, items in retained.items():
        adverse = m.chain.cap.downside(items, alt)
        assert len(items) == len(adverse) and all(a is b for a, b in zip(items, adverse))
        rows, tape = m.src.pack_rows(items, paid, market, grid)
        legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                 release=[l["j"] for l in t["legs"]]) for t in items}
        assert len(rows) == len(legs)
        data[label] = dict(rows=rows, legs=legs, original=len(groups[label]), payers=len(paid & legs.keys()))
        tapes[label] = tape
    (folder/f"{name}.gz").write_bytes(m.c.pack(data))
    np.savez(folder/f"{name}.npz", **tapes)
    return dict(proof=decisions, source=len(proof), allowed=len(allowed), eligible=len(allowed & paid),
                kept=len(keep), kept_payer=len(keep & paid),
                missing=sum(v["reference"] is None or v["close"] is None for v in decisions.values()),
                ties=sum(v["reference"] is not None and v["close"] == v["reference"] for v in decisions.values()))


def matrix(group, tape, grid, bars, references, folder):
    import pandas as pd
    import vectorbt as vbt

    rows, legs = group["rows"], group["legs"]
    stats = {}

    def apply(clock, column):
        key = cover.KEYS[int(column)]
        fraction, cfg = key.split("@")
        base = references[key]
        nav, orders, result = week.account(rows, tape, grid, key, legs, bars)
        assert len(clock) == len(nav) and key not in stats
        result["passed"] = week.qualified(result)
        if not result["insolvent"]:
            result["audit"] = m.audit(rows, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction)
            result["stress_passed"] = week.qualified(result, stress=True)
            omitted = {r["event"] for r in base["orders"] if r["event"] not in legs}
            result["influence"] = week.influence(base, result, omitted)
        result["base"] = {k: base[k] for k in ("trades", "win", "end", "max_dd", "components")}
        stats[key] = result
        return nav[:, None]

    indicator = vbt.IndicatorFactory(input_names=["clock"], param_names=["account"],
                                     output_names=["nav"]).from_apply_func(apply)
    frame = indicator.run(pd.Series(grid), list(range(len(cover.KEYS)))).nav
    valid = [i for i, k in enumerate(cover.KEYS) if not stats[k]["insolvent"]]
    assert list(stats) == list(cover.KEYS) and list(frame.columns[(frame > 0).all(axis=0)]) == valid
    if valid:
        ret = frame[valid].vbt.to_returns().vbt.returns(freq="5min")
        np.testing.assert_allclose(ret.total()+1, [stats[cover.KEYS[i]]["end"]/m.c.CAPITAL for i in valid],
                                   rtol=1.e-9, atol=1.e-9)
        np.testing.assert_allclose(-ret.max_drawdown(), [stats[cover.KEYS[i]]["max_dd"] for i in valid],
                                   rtol=0, atol=1.e-8)
    return dict(accounts=stats, original=group["original"], kept=len(rows), eligible=group["payers"])


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    earlier = m.p.archive(history.SOURCE, history.SHA)
    old = m.p.archive(pair.SOURCE, pair.SHA)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == old["runtime"] == earlier["runtime"]
    results = {}
    for name in history.NAMES:
        inputs = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
        results[name] = {}
        with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as file:
            bars = dict(file)
        with np.load(folder/f"{name}.npz", allow_pickle=False) as data:
            for label in cover.CLOCKS:
                if name == history.prior.NAME:
                    base = earlier["accounts"][label]
                else:
                    base = {k: t["base"] for k, t in old["periods"][name][label].items()}
                results[name][label] = matrix(inputs[label], data[label], data["grid"], bars, base, folder)
        test = results[name]["all"]["accounts"][cover.KEYS[1]]
        print(name, test["trades"], round(test["end"], 2), round(test["max_dd"]*100, 2), flush=True)
    (folder/"output.gz").write_bytes(m.c.pack(dict(runtime=runtime, periods=results)))


def main(root):
    target = root/"okx26-mac-v6-settlement-move.json.gz"
    if target.exists():
        raise FileExistsError(target)
    earlier = m.p.archive(history.SOURCE, history.SHA)
    old = m.p.archive(pair.SOURCE, pair.SHA)
    base = m.frozen.extra.frozen
    ref = m.p.archive(base.SOURCE, base.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    fixed = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(earlier[k] == old[k] == result[k] for k in ("risk", "versions", "costs"))
    assert tuple(old["keys"]) == cover.KEYS and result["costs"] == [m.c.MAKER, m.c.TAKER, m.c.SLIP]
    files = [Path(f) for f in (__file__, RULE, week.__file__, week.prior.__file__, m.__file__, m.RULE,
                               m.src.__file__, m.c.__file__, m.rule.clock.__file__, m.policy.shadow.__file__)]
    # The later archive added an opt-in no-relay mode. Require exact baseline
    # parity in every cell before using its current default sizing code.
    archive = week.prior.ceiling
    control = m.p.archive(archive.REFERENCE, archive.DIGEST)
    assert all(control["periods"][n][c][k]["base"] == old["periods"][n][c][k]["base"]
               for n in old["periods"] for c in cover.CLOCKS for k in cover.KEYS)
    assert all(control["sources"][f.name] == m.o.sha(f) for f in files if f.name in control["sources"])
    result.update(windows={**earlier["windows"], **old["windows"]}, keys=cover.KEYS, locked=cover.KEYS[1],
                  sources={**control["sources"], **{p.name: m.o.sha(p) for p in files}},
                  inputs=list(dict.fromkeys([*old["inputs"], pair.SHA, archive.DIGEST, history.SHA, m.rule.clock.SHA,
                                              base.SHA, m.policy.weeks.SHA])), selection={},
                  stress_bars={history.prior.NAME: earlier["stress_bars"], **old["stress_bars"]},
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        obs, exe = m.rule.clock.build(folder), build(folder)
        for name in history.NAMES:
            if name == history.prior.NAME:
                _, (book, market, grid, prior, _) = history.prior.source.earlier()
                proof = prior["proof"]
                assert proof == earlier["proof"]
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
                proof = ref["periods"][name]["proof"]
            result["selection"][name] = prepare(folder, name, book, proof, market, grid, closed, obs, exe,
                                                 result["stress_bars"][name])
            print(name, result["selection"][name]["kept"], flush=True)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

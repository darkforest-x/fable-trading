"""Fill the missing two-seat payer-only ceilings on the first registered Mac half.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_prior_payers <directory>
The path-dependent maxima require perfect foresight. Never return their event
lists to a chronological entry or parameter selector. No virtual quote can pay.
"""
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_m3_supply as supply

bound, search, week = supply.bound, supply.search, supply.week
m, history = supply.m, supply.history
NAME = history.prior.NAME
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_prior_payers"
SOURCE = m.p.ROOT/"exp-spike-mac-v6-prior-grid-okx26-20261220-v1"/"okx26-mac-v6-prior-grid.json.gz"
SHA = "ac940d16890d1a613c6a28f3e77d031de4bff8584ed9daf1ce8c1ba44fab2dc3"


def keys():
    return [k for k, (slots, _) in history.grid_keys().items() if slots == 2]


def summarize(records):
    """Strict M5 feasibility. A failing wick witness alone cannot rule out any alternative."""
    passed, wick, actual = [], [], []
    for k, r in records.items():
        a = r["bounded"]
        assert not a["insolvent"] and a["max_dd"] < search.LIMIT
        assert a["intrabar"]["wick_dd"] >= a["max_dd"]-1.e-9
        assert a["passed"] == week.qualified(a) and a["stress_passed"] == week.qualified(a, stress=True)
        if a["passed"]:
            passed.append(k)
        if a["stress_passed"]:
            wick.append(k)
        if r["base_dd"] < search.LIMIT:
            assert r["base_end"] <= a["end"]+1.e-6
            if r["base_end"] > m.TARGET:
                actual.append(k)
    assert set(actual) <= set(passed) and set(wick) <= set(passed)
    best = max(records, key=lambda k: records[k]["bounded"]["end"])
    return dict(best=best, passed=passed, stress_witnesses=wick, chronological=actual)


def evaluate_key(folder, k, quotes, eligible, tape, grid, legs, bars, reference):
    original_nav, _, original = week.account(quotes, tape, grid, k, legs, bars)
    assert not original["insolvent"] and not reference["insolvent"]
    week.cover.check_original(original, reference, reference.get("orders"))
    fraction, cfg = k.split("@")
    best, proof = search.optimize(eligible, tape, reference["scale"], fraction)
    selected = [eligible[i] for i in best[2]]
    nav, orders, result = week.account(selected, tape, grid, k, legs, bars)
    bound.certify(nav, result, best, eligible)
    funded = {o["event"] for o in original["orders"]}
    assert funded <= {r["event"] for r in eligible}
    result.update(audit=m.audit(selected, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction),
                  outside_original=sum(t["event"] not in funded for t in orders),
                  passed=week.qualified(result), stress_passed=week.qualified(result, stress=True))
    proof.update(base_end=original["end"], base_dd=original["max_dd"], payers=len(eligible), bounded=result)
    return proof, original_nav, nav


def check(frame, values, field, drawdown):
    returns = frame.vbt.to_returns().vbt.returns(freq="5min")
    np.testing.assert_allclose(returns.total()+1, [v[field]/m.c.CAPITAL for v in values], rtol=1.e-9, atol=1.e-9)
    np.testing.assert_allclose(-returns.max_drawdown(), [v[drawdown] for v in values], rtol=0, atol=1.e-8)


def scan(folder, label, data, tape, grid, bars, baseline, cached):
    import pandas as pd
    import vectorbt as vbt

    quotes, eligible = bound.restore(data["rows"], baseline[supply.LOCKED])
    assert quotes == sorted(quotes, key=m.frozen.exact.limit.order)
    permitted = {t["event"] for t in eligible}
    assert len(permitted) == len(eligible)
    panel = keys()
    assert len(panel) == 160 and set(cached) < set(panel) <= baseline.keys()
    assert len(cached) == 8
    output = dict(cached)
    for k, row in cached.items():
        assert row["payers"] == len(eligible)
        assert row["base_end"] == baseline[k]["end"] and row["base_dd"] == baseline[k]["max_dd"]
        assert {o["event"] for o in row["bounded"]["orders"]} <= permitted

    def apply(clock, index):
        k = panel[int(index)]
        assert len(clock) == len(grid) and k not in output and baseline[k]["slots"] == 2
        assert k.endswith("@2x"+str(baseline[k]["scale"]))
        output[k], actual, oracle = evaluate_key(folder, k, quotes, eligible, tape, grid, data["legs"],
                                                bars, baseline[k])
        return actual[:, None], oracle[:, None]

    indicator = vbt.IndicatorFactory(input_names=["clock"], param_names=["cell"],
                                     output_names=["actual", "oracle"]).from_apply_func(apply)
    for fraction in m.EIGHTHS:
        cells = [i for i, k in enumerate(panel) if k.startswith(fraction+"@") and k not in cached]
        assert len(cells) > 1
        results = indicator.run(pd.Series(grid), cells)
        new = [output[panel[i]] for i in cells]
        check(results.actual, new, "base_end", "base_dd")
        check(results.oracle, [v["bounded"] for v in new], "end", "max_dd")
    accounts = {k: output[k] for k in panel}
    assert accounts.keys() == output.keys() and len({v["evaluated"] for v in accounts.values()}) == 1
    totals = summarize(accounts)
    print(label, len(totals["passed"]), totals["best"], round(accounts[totals["best"]]["bounded"]["end"], 2),
          flush=True)
    return dict(accounts=accounts, summary=totals, reused=sorted(cached), payers=len(eligible))


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    old = m.p.archive(supply.SOURCE, supply.SHA)
    original = m.p.archive(SOURCE, SHA)
    assert old["runtime"] == [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    data = json.loads(gzip.decompress((folder/"books.gz").read_bytes()))
    with np.load(folder/f"{NAME}-stress.npz", allow_pickle=False) as f:
        bars = dict(f)
    output = {}
    with np.load(folder/"paths.npz", allow_pickle=False) as file:
        for label in history.CLOCKS:
            output[label] = scan(folder, label, data[label], file[label], file["grid"], bars,
                                 original["periods"][NAME][label], old["periods"][NAME][label]["payer"])
    (folder/"out.gz").write_bytes(m.c.pack({NAME: output}))


def main(root):
    target = root/"okx26-mac-v6-prior-payers.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(supply.SOURCE, supply.SHA)
    original = m.p.archive(SOURCE, SHA)
    prior = m.p.archive(history.SOURCE, history.SHA)
    assert all(old[k] == original[k] == prior[k] for k in
               ("versions", "costs", "risk", "max_dd", "target", "runtime", "swift_version", "stress_bars", "counts"))
    assert old["windows"][NAME] == original["windows"][NAME] == prior["windows"][NAME]
    assert old["locked"] == supply.LOCKED
    assert set(original["reused"]) == {old["reference"], old["locked"], *old["hindsight"]}
    assert old["max_dd"] == search.LIMIT and old["target"] == m.TARGET
    assert old["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    assert history.SHA in old["inputs"] and history.SHA in original["inputs"]
    sources = dict(old["sources"])
    for file in map(Path, (bound.__file__, search.__file__, search.prior.__file__, m.__file__, m.RULE,
                           history.__file__, history.prior.source.__file__, week.__file__, m.c.__file__, m.src.__file__)):
        assert sources[file.name] == m.o.sha(file)
    for file in map(Path, (__file__, supply.__file__)):
        sources[file.name] = m.o.sha(file)
    result = {k: old[k] for k in ("versions", "risk", "costs", "max_dd", "target", "locked", "windows",
                                   "counts", "stress_bars", "runtime", "swift_version")}
    result.update(sources=sources, inputs=list(dict.fromkeys([*old["inputs"], history.SHA, SHA, supply.SHA])),
                  hindsight_only=True, keys=keys())
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        bound.prepare(folder, prior)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result["periods"] = json.loads(gzip.decompress((folder/"out.gz").read_bytes()))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

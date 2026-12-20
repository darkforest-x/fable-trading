"""Replay the already selected Mac books on the registered earlier half.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_prior_half <directory>
The fixed settings were chosen later. This is a backward stress, never an
as-of rank, independent forward claim or new source of parameter selection.
"""
import gzip
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_week_influence as week

m, verify = week.m, week.verify
source, early = m.rule.source, m.rule.source.early
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_prior_half"
NAME = early.rec.NAME
V5 = "8/8@2x1"


def settings(scan):
    """Reproduce the later study without seeing any of the earlier stress outputs."""
    locked = m.pick({n: scan["periods"][n] for n in m.EARLIER})
    assert locked == scan["locked"] == "4/8@2x7"
    hindsight = sorted(k for k, row in scan["periods"]["recent"]["all"].items() if week.qualified(row))
    assert set(scan["receipts"]["recent"]) == set(hindsight) | {locked}
    assert len(hindsight) == 6 and all(k.split("@")[1].startswith("2x") for k in hindsight)
    return [V5, locked, *hindsight]


def clock_checks(proof, decisions, start, end):
    """The first ranking account has no prior summary. Demand actual strictly earlier settlements."""
    assert proof.keys() == decisions.keys() and proof
    for k, row in proof.items():
        d = decisions[k]
        assert d["allowed"] and d.get("excluded") is None and d.get("cutoff") is None
        assert start <= row["settlement"] < row["signal"] < end
        assert row["rate"] is not None and row["keep"] == (row["rate"]*row["side"] > 0)
        assert row["signal"] == d["signal"] and row["symbol"] == d["symbol"]
    return dict(first_signal=min(t["signal"] for t in proof.values()),
                first_used_settlement=min(t["settlement"] for t in proof.values()),
                last_signal=max(t["signal"] for t in proof.values()))


def prepare(folder, result):
    """Use the registered prior roster and reconstruct every allocation and native mark."""
    engine, (book, market, grid, ref, _) = source.earlier()
    assert all(engine[k] == result[k] for k in ("risk", "costs", "versions"))
    start, end = early.rec.BASE.WINDOWS[NAME]
    assert grid[288] == start and grid[-1] == end and end == m.chain.WINDOWS[m.EARLIER[0]][0]
    assert np.all(np.diff(grid) == m.o.FIVE)
    rates = early.rec.inputs()[0]["funding"]
    proof = ref["proof"]
    eligible = early.payment(book, market, grid, rates, ref)
    assert eligible == set(ref["eligible"]) == m.policy.shadow.labels(book, proof)
    decisions = m.rule.clock.select(proof, {}, m.rule.clock.build(folder))
    clocks = clock_checks(proof, decisions, start, end)
    groups = dict(m.chain.cc.groups(book["tickets"]))
    early.paired(groups)
    early.paired({k: [t for t in ts if t["event"] in eligible] for k, ts in groups.items()})
    matched = {t["event"] for t in groups["matched"]}
    missing = sorted(proof.keys()-matched)
    alternative = {m.chain.cap.key(t): t for t in book["alternative"]}
    result.update(windows=engine["windows"], proof=proof, clocks=clocks, unmatched=missing,
                  eligible=len(eligible), unpaired_eligible=len(eligible-set(matched)),
                  instruments=sorted(market), originals={}, changed={}, counts={})
    result["stress_bars"] = m.ranges((None, None, None, market, grid), folder, NAME)
    export, arrays = {}, dict(grid=grid)
    for label, items in groups.items():
        ref_account = ref["accounts"][label]
        result["originals"][label] = {k: ref_account[k] for k in
                                       ("accepted", "trades", "win", "virtual", "end", "max_dd", "components")}
        result["counts"][label] = dict(total=len(items), eligible=sum(t["event"] in eligible for t in items))
        assert ref_account["total"] == len(items)
        adverse = m.chain.cap.downside(items, alternative)
        result["changed"][label] = [a["event"] for a, b in zip(items, adverse) if a is not b]
        for suffix, quotes in (("", items), ("_adverse", adverse)):
            if suffix and not result["changed"][label]:
                continue
            rows, tape = m.src.pack_rows(quotes, eligible, market, grid)
            if not suffix:
                m.src.verify_original(rows, tape, grid, ref_account)
            legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                     release=[v["j"] for v in t["legs"]]) for t in quotes}
            assert len(legs) == len(rows)
            export[label+suffix], arrays[label+suffix] = dict(rows=rows, legs=legs), tape
    (folder/"books.gz").write_bytes(m.c.pack(export))
    np.savez(folder/"paths.npz", **arrays)


def account_matrix(folder, keys, group, tape, grid, bars):
    """Fixed archived settings on the identical NautilusTrader cashflows. Check VectorBT totals."""
    import pandas as pd
    import vectorbt as vbt

    rows, legs = group["rows"], group["legs"]
    stats = {}

    def apply(clock, column):
        key = keys[int(column)]
        opening, cfg = key.split("@")
        nav, orders, info = week.account(rows, tape, grid, key, legs, bars)
        assert len(clock) == len(nav) and key not in stats
        info.update(passed=False, stress_passed=False)
        if not info["insolvent"]:
            info["audit"] = m.audit(rows, tape, grid, cfg, orders, folder/"risk", folder/"seat", opening)
            info.update(passed=week.qualified(info), stress_passed=week.qualified(info, stress=True))
        stats[key] = info
        return nav[:, None]

    indicator = vbt.IndicatorFactory(input_names=["clock"], param_names=["book"],
                                     output_names=["nav"]).from_apply_func(apply)
    frame = indicator.run(pd.Series(grid), list(range(len(keys)))).nav
    valid = [i for i, k in enumerate(keys) if not stats[k]["insolvent"]]
    assert list(stats) == keys and list(frame.columns[(frame > 0).all(axis=0)]) == valid
    returns = frame[valid].vbt.to_returns().vbt.returns(freq="5min")
    np.testing.assert_allclose(returns.total()+1, [stats[keys[i]]["end"]/m.c.CAPITAL for i in valid],
                               rtol=1.e-9, atol=1.e-10)
    np.testing.assert_allclose(-returns.max_drawdown(), [stats[keys[i]]["max_dd"] for i in valid], atol=1.e-9)
    return stats


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    scan = m.p.archive(verify.FILE, verify.DIGEST)
    keys = settings(scan)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == scan["runtime"]
    inputs = json.loads(gzip.decompress((folder/"books.gz").read_bytes()))
    with np.load(folder/f"{NAME}-stress.npz", allow_pickle=False) as file:
        bars = dict(file)
    with np.load(folder/"paths.npz", allow_pickle=False) as data:
        accounts = {k: account_matrix(folder, keys, v, data[k], data["grid"], bars) for k, v in inputs.items()}
    (folder/"out.gz").write_bytes(m.c.pack(dict(runtime=runtime, accounts=accounts)))


def compare(original, strict):
    """Separate the original uncapped payer allocations from the common-budget V5 reference."""
    same = [r["event"] for r in original["accepted"]] == [r["event"] for r in strict["orders"]]
    exact = same and all(isclose(r[k], s[k], abs_tol=1.e-7) for r, s in zip(original["accepted"], strict["orders"])
                         for k in ("units", "equity", "risk", "net"))
    if exact:
        assert all(isclose(original[k], strict[k], abs_tol=1.e-7) for k in ("end", "max_dd"))
    return dict(same_events=same, same_sizes=exact, difference=strict["end"]-original["end"])


def main(root):
    target = root/"okx26-mac-v6-prior-half.json.gz"
    if target.exists():
        raise FileExistsError(target)
    scan = m.p.archive(verify.FILE, verify.DIGEST)
    ref = m.p.archive(early.PREVIOUS, early.VERIFIED)
    result, _ = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == ref[k] for k in ("risk", "versions", "costs"))
    assert result["risk"] == scan["reference_risk"] and result["costs"] == scan["costs"]
    keys = settings(scan)
    files = [__file__, week.__file__, m.__file__, m.c.__file__, m.src.__file__, m.RULE, m.rule.clock.RULE,
             m.rule.clock.__file__, source.__file__, early.__file__, m.policy.shadow.__file__, early.rec.__file__]
    result.update(sources={Path(p).name: m.o.sha(Path(p)) for p in files},
                  inputs=list(dict.fromkeys([*ref["inputs"], early.VERIFIED, early.SHA, verify.DIGEST])),
                  locked=keys[1], reference=V5, hindsight=keys[2:], target=m.TARGET, max_dd=m.src.MAX_DD,
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        prepare(folder, result)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"out.gz").read_bytes())))
    result["comparison"] = {label: compare(orig, result["accounts"][label][V5])
                            for label, orig in result["originals"].items()}
    for k, row in result["accounts"]["all"].items():
        print(k, row["trades"], round(row["end"], 2), round(100*row["max_dd"], 2), flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

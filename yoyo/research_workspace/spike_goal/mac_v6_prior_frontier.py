"""Check the two registered Mac opportunity ceilings on the missing earlier half.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_prior_frontier <directory>
The oracle sees all future receipts. Only the chronological ledgers are
reproducible policies. Never use an oracle subset to choose a live entry.
"""
import gzip
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_calendar_frontier as calendar
from . import mac_v6_prior_grid as history

m, week, search = calendar.m, calendar.week, calendar.search
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_prior_frontier"
SOURCE = m.p.ROOT/"exp-spike-mac-v6-calendar-frontier-okx26-20261220-v1"/"okx26-mac-v6-calendar-frontier.json.gz"
SHA = "31523c4255c687280edcd0f582610dbd347a3122e2258ca77e0b035dbb14d10d"


def prepare(folder, old):
    engine, (book, market, grid, ref, _) = history.prior.source.earlier()
    assert all(old[k] == engine[k] for k in ("windows", "versions", "risk", "costs"))
    assert ref["proof"] == old["proof"] and not any(old["changed"].values())
    eligible = m.policy.shadow.labels(book, ref["proof"])
    groups = dict(m.chain.cc.groups(book["tickets"]))
    history.prior.early.paired(groups)
    history.prior.early.paired({k: [t for t in ts if t["event"] in eligible] for k, ts in groups.items()})
    alt = {m.chain.cap.key(t): t for t in book["alternative"]}
    assert m.ranges((None, None, None, market, grid), folder, history.prior.NAME) == old["stress_bars"]
    inputs, arrays = {}, dict(grid=grid)
    for label, ts in groups.items():
        selected = {t["event"] for t in ts}
        counts = old["counts"][label]
        assert len(selected) == len(ts) == counts["total"] and len(selected & eligible) == counts["eligible"]
        adverse = m.chain.cap.downside(ts, alt)
        assert len(adverse) == len(ts) and all(a is b for a, b in zip(ts, adverse))
        rows, arrays[label] = m.src.pack_rows(ts, selected, market, grid)
        m.src.verify_original(rows, arrays[label], grid, ref["accounts"][label])
        for row in rows:
            row["prior_payer"] = row["event"] in eligible
        legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                 release=[leg["j"] for leg in t["legs"]]) for t in ts}
        inputs[label] = dict(rows=rows, legs=legs)
    (folder/"books.gz").write_bytes(m.c.pack(inputs))
    np.savez(folder/"paths.npz", **arrays)


def restore(rows, baseline):
    """Re-enable virtual seats and verify eligibility without looking at future profit."""
    quotes = [dict(t, payer=t["prior_payer"]) for t in rows]
    eligible = [t for t in quotes if t["payer"]]
    assert all(t["payer"] for t in rows)
    assert {o["event"] for o in baseline["orders"]} <= {t["event"] for t in eligible}
    return quotes, eligible


def certify(nav, result, best, eligible):
    """Only an exact path under the strict drawdown gate can witness the ceiling."""
    wealth, ratio, path = best
    assert result["max_dd"] < search.LIMIT and not result["insolvent"]
    assert list(path) == sorted(set(path)) and all(0 <= j < len(eligible) for j in path)
    assert [o["event"] for o in result["orders"]] == [eligible[j]["event"] for j in path]
    assert isclose(wealth, result["end"], rel_tol=1.e-9)
    assert isclose(ratio, result["end"]/nav.max(), rel_tol=1.e-9)
    assert isclose(m.c.drawdown(nav)[0], result["max_dd"], abs_tol=1.e-10)
    assert isclose(nav[-1], result["end"], rel_tol=1.e-9)


def compare(folder, key, rows, tape, grid, legs, bars, baseline):
    quotes, eligible = restore(rows, baseline)
    base_nav, _, base = week.account(quotes, tape, grid, key, legs, bars)
    week.check_full(base, baseline, baseline["orders"])
    fraction, cfg = key.split("@")
    assert cfg.startswith("2x")
    best, proof = search.optimize(eligible, tape, int(cfg.split("x")[1]), fraction)
    subset = [eligible[j] for j in best[2]]
    nav, orders, bounded = week.account(subset, tape, grid, key, legs, bars)
    certify(nav, bounded, best, eligible)
    assert bounded["end"] >= m.c.CAPITAL-1.e-7
    assert base["max_dd"] >= search.LIMIT or bounded["end"]+1.e-7 >= base["end"]
    funded = {t["event"] for t in base["orders"]}
    bounded.update(audit=m.audit(subset, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction),
                   outside_original=sum(t["event"] not in funded for t in orders),
                   passed=week.qualified(bounded), stress_passed=week.qualified(bounded, stress=True))
    proof.update(base_end=base["end"], base_dd=base["max_dd"], payers=len(eligible), bounded=bounded)
    return proof, [(base, base_nav), (bounded, nav)]


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    old = m.p.archive(history.SOURCE, history.SHA)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert old["runtime"] == runtime
    locked = old["locked"]
    keys = [old["reference"], locked, *old["hindsight"]]
    data = json.loads(gzip.decompress((folder/"books.gz").read_bytes()))
    with np.load(folder/f"{history.prior.NAME}-stress.npz", allow_pickle=False) as file:
        bars = dict(file)
    output = {}
    with np.load(folder/"paths.npz", allow_pickle=False) as tapes:
        for label in history.CLOCKS:
            args = (data[label]["rows"], tapes[label], tapes["grid"], data[label]["legs"], bars)
            accounts, checks = {}, []
            for key in keys:
                accounts[key], runs = compare(folder, key, *args, old["accounts"][label][key])
                checks.extend(runs)
            full, extra = calendar.compare(folder, locked, *args, old["accounts"][label][locked], accounts[locked])
            assert full["restricted_end"] == accounts[locked]["bounded"]["end"]
            checks.extend([extra[1], extra[3]])
            returns = pd.DataFrame({i: r[1] for i, r in enumerate(checks)}).vbt.to_returns().vbt.returns(freq="5min")
            np.testing.assert_allclose(returns.total()+1, [r[0]["end"]/m.c.CAPITAL for r in checks],
                                       rtol=1.e-9, atol=1.e-9)
            np.testing.assert_allclose(-returns.max_drawdown(), [r[0]["max_dd"] for r in checks],
                                       rtol=0, atol=1.e-8)
            output[label] = dict(payer=accounts, full=full, verified=len(checks))
            print(label, round(accounts[locked]["bounded"]["end"], 2), round(full["bounded"]["end"], 2),
                  full["evaluated"], flush=True)
    (folder/"out.gz").write_bytes(m.c.pack(dict(periods={history.prior.NAME: output}, runtime=runtime)))


def main(root):
    target = root/"okx26-mac-v6-prior-frontier.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(history.SOURCE, history.SHA)
    original = m.p.archive(SOURCE, SHA)
    controls = m.p.archive(calendar.SOURCE, calendar.SHA)
    assert all(old[k] == original[k] == controls[k] for k in
               ("runtime", "costs", "versions", "risk", "target", "max_dd", "locked"))
    assert old["hindsight"] == controls["hindsight"] and old["max_dd"] == search.LIMIT
    assert old["windows"][history.prior.NAME][1] == original["windows"][m.EARLIER[0]][0]
    sources = {**original["sources"], **old["sources"]}
    for src in map(Path, [m.__file__, m.RULE, m.c.__file__, m.src.__file__, week.__file__,
                          calendar.__file__, search.__file__, search.prior.__file__, history.prior.source.__file__]):
        assert sources[src.name] == m.o.sha(src)
    sources.update({p.name: m.o.sha(p) for p in map(Path, [__file__, history.__file__])})
    result = {k: old[k] for k in ("versions", "risk", "costs", "max_dd", "target", "locked", "reference",
                                   "hindsight", "windows", "counts", "stress_bars", "unmatched")}
    result.update(sources=sources, inputs=list(dict.fromkeys([*old["inputs"], history.SHA, SHA, calendar.SHA])),
                  hindsight_only=["payer.bounded", "full.bounded"],
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        prepare(folder, old)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"out.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

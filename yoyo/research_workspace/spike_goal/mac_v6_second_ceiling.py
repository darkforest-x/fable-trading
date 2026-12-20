"""Hindsight-only ceiling on second-entry vetoes at the previously locked size.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_second_ceiling <directory>
Add --all-entries to also relax flat-book entries in a separate diagnostic.
The fixed two-seat schedule includes rejected orders as reservations. At a
flat boundary no funded leg carries forward, so the maximal terminal factors
of consecutive components multiply. Never use a maximizing mask at entry.
"""
import gzip
import json
from math import isclose, prod
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_second_cover as cover

m = cover.m
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_second_ceiling"
REFERENCE = m.p.ROOT/"exp-spike-mac-v6-no-relay-okx26-20261220-v1"/"okx26-mac-v6-no-relay.json.gz"
DIGEST = "372944978c47500079eadd2f68ed6e8185d823846611bb6e6bae5f5e1f0a046a"
LOCKED = "4/8@2x7"


def components(rows):
    """Split funded opportunities at the final exit, including same-close releases."""
    block, end = [], -1
    for row in rows:
        assert row["i"] < row["last"] and row["payer"]
        if block and row["i"] >= end:
            yield block
            block = []
        block.append(row)
        end = max(end, row["last"])
    if block:
        yield block


def run(rows, tape, n, gate=None, *, all_entries=False):
    if all_entries and gate is not None:
        rows = [dict(t, payer=t["payer"] and gate[t["event"]]) for t in rows]
        gate = None
    return m.weights(rows, tape, n, 2, 7, variant="4/8", second_eligible=gate)


def enumerate_block(block, tape, *, all_entries=False, mandatory=frozenset()):
    """Enumerate veto permissions. In the default arm a flat book must take its next payer."""
    start = block[0]["i"]
    rows = [dict(t, i=t["i"]-start, last=t["last"]-start) for t in block]
    size = 1+max(t["last"] for t in rows)
    factors, signatures = [], set()
    if mandatory and not all_entries:
        raise ValueError("Mandatory masks require explicit funding choices")
    optional = [v for v in rows if v["event"] not in mandatory] if all_entries else rows[1:]
    for mask in range(1 << len(optional)):
        gate = {r["event"]: True for r in rows}
        gate.update({v["event"]: bool(mask & (1 << j)) for j, v in enumerate(optional)})
        nav, _, orders, states = run(rows, tape, size, gate, all_entries=all_entries)
        # No path can change the shadow schedule via a binding zero budget.
        # A DD-compliant account starts each block above 499. Verify absolute
        # epsilon cutoffs stay inactive even on a half-leg at this lower bound.
        assert set(states.values()) <= {"virtual", "funded"} and len(states) == len(rows)
        assert min(nav) > 0 and all(t["risk"]*.5*(1-m.src.MAX_DD) > m.src.EPS for t in orders)
        signatures.add(tuple(t["event"] for t in orders))
        factors.append(float(nav[-1]/m.c.CAPITAL))
    best = int(np.argmax(factors))
    if all_entries:
        assert len(signatures) == len(factors)
        if len(optional) == len(rows):
            assert factors[0] == 1.
    veto = [t["event"] for j, t in enumerate(optional) if not (best & (1 << j))]
    return dict(events=[t["event"] for t in rows], factors=factors, outcomes=len(signatures),
                best=best, veto_permissions=veto, terminal=factors[best], baseline=factors[-1])


def ceiling(rows, tape, grid, reference, *, all_entries=False):
    """Check the all-allowed product and replay the hindsight witness on all shadow seats."""
    assert rows == sorted(rows, key=m.frozen.exact.limit.order)
    nav, nominal, fills, states = run(rows, tape, len(grid))
    assert "budget" not in states.values()
    base = m.metrics(rows, nav, nominal, fills, states, 2, 7)
    assert not base["insolvent"] and base["trades"] == reference["trades"]
    assert all(isclose(base[k], reference[k], abs_tol=1e-7) for k in ("end", "max_dd"))
    funded = [v for v in rows if states[v["event"]] == "funded"]
    blocks = [enumerate_block(block, tape, all_entries=all_entries) for block in components(funded)]
    assert isclose(m.c.CAPITAL*prod(t["baseline"] for t in blocks), base["end"], rel_tol=1e-10)
    maximum = m.c.CAPITAL*prod(t["terminal"] for t in blocks)
    veto = {k for block in blocks for k in block["veto_permissions"]}
    gate = {v["event"]: v["event"] not in veto for v in rows}
    final, exposure, chosen, status = run(rows, tape, len(grid), gate, all_entries=all_entries)
    assert status.keys() == states.keys()
    skipped = []
    for k, state in states.items():
        if status[k] != state:
            assert state == "funded" and status[k] == "virtual" and k in veto
            skipped.append(k)
    witness = m.metrics(rows, final, exposure, chosen, status, 2, 7)
    assert isclose(witness["end"], maximum, rel_tol=1e-10)
    assert witness["end"]+1e-7 >= base["end"]
    assert min(final) > 0
    return dict(base=base, witness=witness, upper=maximum, components=blocks,
                masks=sum(len(t["factors"]) for t in blocks), skipped=skipped), (nav, final)


def evaluate(folder, all_entries=False):
    import pandas as pd
    import vectorbt as vbt
    old = m.p.archive(REFERENCE, DIGEST)
    result = dict(runtime=[sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__],
                  periods={})
    assert result["runtime"] == old["runtime"]
    for name in m.EARLIER + m.LATER:
        rows = json.loads((folder/f"{name}.json").read_bytes())
        output = result["periods"][name] = {}
        curves, comparisons = {}, []
        with np.load(folder/f"{name}.npz", allow_pickle=False) as tapes:
            for label in cover.CLOCKS:
                ref = old["periods"][name][label][LOCKED]
                record, balances = ceiling(rows[label], tapes[label], tapes["grid"], ref["base"],
                                           all_entries=all_entries)
                cover.check_original(record["base"], ref["base"], None)
                assert record["upper"] >= ref["no_relay"]["end"]-1e-7
                for k, values in zip(("base", "witness"), balances, strict=True):
                    curves[label+"_"+k] = values
                    comparisons.append(record[k])
                alt = label+"_adverse"
                if alt in rows:
                    stress, _ = ceiling(rows[alt], tapes[alt], tapes["grid"], ref["base"]["stress"],
                                        all_entries=all_entries)
                    record["adverse"] = stress
                output[label] = record
        returns = pd.DataFrame(curves).vbt.to_returns().vbt.returns(freq="5min")
        np.testing.assert_allclose(returns.total()+1, [v["end"]/m.c.CAPITAL for v in comparisons],
                                   atol=1e-9, rtol=1e-10)
        np.testing.assert_allclose(-returns.max_drawdown(), [v["max_dd"] for v in comparisons],
                                   atol=1e-9, rtol=1e-10)
        print(name, [round(t["upper"], 2) for t in output.values()], flush=True)
    (folder/"result.gz").write_bytes(m.c.pack(result))


def main(root, all_entries=False):
    slug = "all" if all_entries else "second"
    target = root/f"okx26-mac-v6-{slug}-ceiling.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(REFERENCE, DIGEST)
    archive = m.p.archive(cover.verify.FILE, cover.verify.DIGEST)
    assert LOCKED == archive["locked"] == m.pick({n: archive["periods"][n] for n in m.EARLIER})
    original = m.p.archive(m.rule.archive.SOURCE, m.rule.archive.SHA)
    fixed = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    base = m.p.archive(m.frozen.extra.frozen.SOURCE, m.frozen.extra.frozen.SHA)
    seat = m.p.archive(m.SOURCE, m.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == old[k] for k in ("risk", "versions", "costs"))
    assert {k: tuple(v) for k, v in old["windows"].items()} == m.chain.WINDOWS
    for path in map(Path, [m.__file__, cover.__file__, m.src.__file__, m.c.__file__]):
        assert old["sources"][path.name] == m.o.sha(path)
    result.update(locked=LOCKED, hindsight_only=True, windows=m.chain.WINDOWS, inputs=[*old["inputs"], DIGEST],
                  sources={**old["sources"], Path(__file__).name: m.o.sha(Path(__file__))}, counts=old["counts"])
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        obs, seats = m.rule.clock.build(folder), m.policy.shadow.seat.build(folder)
        for name in m.EARLIER + m.LATER:
            prepared = m.src.prepare(folder, name, start(name), daily["periods"][name],
                                     base["periods"][name]["proof"], original["periods"][name],
                                     closed, obs, seats)
            assert all(v == seat["periods"][name][k] for k, v in prepared.items())
            print("verified", name, flush=True)
        flag = ["--all-entries"] if all_entries else []
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", *flag, folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"result.gz").read_bytes())))
    if all_entries:
        path = m.p.ROOT/"exp-spike-mac-v6-second-ceiling-okx26-20261220-v1"/"okx26-mac-v6-second-ceiling.json.gz"
        digest = "ed747e5c28d454d0c270ab3150fc665d71dc850dbe117a1276c2d779cd2960ec"
        previous = m.p.archive(path, digest)
        result.update(all_entries=True, inputs=[*result["inputs"], digest])
        for name, group in result["periods"].items():
            for label, value in group.items():
                ref = previous["periods"][name][label]
                assert value["base"] == ref["base"] and value["upper"] >= ref["upper"]-1e-7
                assert value["masks"] == 2*ref["masks"]
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--vectorbt", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--all-entries", action="store_true")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    (evaluate if args.vectorbt else main)(args.directory, args.all_entries)

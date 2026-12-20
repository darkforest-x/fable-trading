"""Bound net terminal wealth at each distance from the locked payer schedule.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_funding_distance <directory>
Every subset may see the future. Neither masks nor their outcomes enter any
signal. Reuse native valuation tapes and verify both archived one-sided bounds.
"""
from collections import defaultdict
import gzip
import json
from math import isclose, prod
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_peer_payer as peer

m, ceiling, cover = peer.m, peer.ceiling, peer.cover
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_funding_distance"
INPUTS = {"peer-payer": "9159bb775e512bbf119548f1e50bc7922229dd05a41bb7df921c451bc9214498",
          "all-ceiling": "01e223770418dea0a0656769ccd75fc55a6b77858b75da6ba9fda2299004c0a3"}


def archive(slug):
    path = m.p.ROOT/f"exp-spike-mac-v6-{slug}-okx26-20261220-v1"/f"okx26-mac-v6-{slug}.json.gz"
    return m.p.archive(path, INPUTS[slug])


def merge(blocks, original):
    """Multiply independent terminal factors, keeping the best path per exact change count."""
    frontier = {0: (m.c.CAPITAL, ())}
    drop, add = [], []
    for b in blocks:
        ids = b["events"]
        initial = sum(1 << i for i, k in enumerate(ids) if k in original)
        assert len(b["factors"]) == 1 << len(ids)
        by_cost = defaultdict(list)
        for mask, value in enumerate(b["factors"]):
            assert value > 0
            by_cost[bin(initial ^ mask).count("1")].append((value, mask))
        drop.append(max(v for mask, v in enumerate(b["factors"]) if mask & initial == mask))
        add.append(max(v for mask, v in enumerate(b["factors"]) if mask & initial == initial))
        best = {changes: max(options) for changes, options in by_cost.items()}
        updated = {}
        for used, (wealth, path) in frontier.items():
            for extra, (factor, mask) in best.items():
                count = used+extra
                if count not in updated or wealth*factor > updated[count][0]:
                    updated[count] = (wealth*factor, path+(mask,))
        frontier = updated
    assert set(frontier) == set(range(1+sum(len(b["events"]) for b in blocks)))
    return frontier, m.c.CAPITAL*prod(drop), m.c.CAPITAL*prod(add)


def envelope(rows, tape, size, ref, prune):
    import pandas as pd
    import vectorbt as vbt  # Register the pandas accessor in the isolated environment.

    base = peer.payment(rows, {})
    nav, _, fills, states = ceiling.run(base, tape, size)
    original = {v["event"] for v in fills}
    assert [r["event"] for r in fills] == [r["event"] for r in ref["base"]["orders"]]
    assert isclose(nav[-1], ref["base"]["end"], rel_tol=1e-10)
    assert "budget" not in states.values()
    seats = [r for r in rows if states[r["event"]] in ("virtual", "funded")]
    blocks = [ceiling.enumerate_block(v, tape, all_entries=True) for v in ceiling.components(seats)]
    frontier, drop, add = merge(blocks, original)
    assert isclose(drop, prune["upper"], rel_tol=1e-10)
    assert isclose(add, ref["bound"]["upper"], rel_tol=1e-10)
    assert isclose(frontier[0][0], nav[-1], rel_tol=1e-10)
    amounts = [frontier[j][0] for j in range(len(frontier))]
    peak = int(np.argmax(amounts))
    first = next((j for j, v in enumerate(amounts) if v > m.TARGET), None)
    witnesses = {}
    for count in sorted({peak} if first is None else {peak, first, first-1}):
        amount, path = frontier[count]
        chosen = {k for b, mask in zip(blocks, path, strict=True)
                  for i, k in enumerate(b["events"]) if mask & (1 << i)}
        gate = {t["event"]: t["event"] in chosen for t in rows}
        final, nominal, funded, status = ceiling.run(rows, tape, size, gate, all_entries=True)
        assert chosen == {v["event"] for v in funded} and len(original ^ chosen) == count
        assert all(status[k] == v for k, v in states.items() if v not in ("virtual", "funded"))
        stats = m.metrics(rows, final, nominal, funded, status, 2, 7)
        assert not stats["insolvent"] and isclose(stats["end"], amount, rel_tol=1e-10)
        returns = pd.Series(final).vbt.to_returns().vbt.returns(freq="5min")
        assert isclose(returns.total()+1, amount/m.c.CAPITAL, rel_tol=1e-10)
        assert isclose(-returns.max_drawdown(), stats["max_dd"], abs_tol=1e-9)
        witnesses[str(count)] = dict(stats, removed=len(original-chosen), added=len(chosen-original),
                                     masks=path)
    return dict(base=ref["base"]["end"], seats=len(seats), original=len(original), drop=drop,
                add=add, blocks=blocks, ends=amounts, first=first, peak=peak, witnesses=witnesses)


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt
    old, prune = archive("peer-payer"), archive("all-ceiling")
    result = dict(runtime=[sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__],
                  periods={})
    assert result["runtime"] == old["runtime"] == prune["runtime"]
    for name in m.EARLIER + m.LATER:
        data = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
        output = result["periods"][name] = {}
        with np.load(folder/f"{name}.npz", allow_pickle=False) as tapes:
            for label in cover.CLOCKS:
                ref = old["periods"][name][label]
                lower = prune["periods"][name][label]
                output[label] = envelope(data[label], tapes[label], len(tapes["grid"]), ref, lower)
        print(name, [(v["first"], round(max(v["ends"]), 2)) for v in output.values()], flush=True)
    (folder/"result.gz").write_bytes(m.c.pack(result))


def main(root):
    target = root/"okx26-mac-v6-funding-distance.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = archive("peer-payer")
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == old[k] for k in ("risk", "versions", "costs"))
    assert old["locked"] == ceiling.LOCKED and old["windows"] == archive("all-ceiling")["windows"]
    for path in map(Path, [peer.__file__, m.__file__, ceiling.__file__, m.src.__file__, m.c.__file__]):
        assert old["sources"][path.name] == m.o.sha(path)
    result.update(locked=ceiling.LOCKED, windows=old["windows"], counts=old["counts"], hindsight_only=True,
                  inputs=[*old["inputs"], *INPUTS.values()], target=m.TARGET,
                  sources={**old["sources"], Path(__file__).name: m.o.sha(Path(__file__))})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for name in m.EARLIER + m.LATER:
            raw, _, broad, market, grid = start(name)
            book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
            alternative = {m.chain.cap.key(t): t for t in book["alternative"]}
            data, tapes = {}, dict(grid=grid)
            for label, items in m.chain.cc.groups(book["tickets"]):
                evidence = {t["event"]: t for t in old["periods"][name][label]["evidence"]}
                subset = [v for v in items if v["event"] in evidence]
                assert len(subset) == len(evidence)
                adverse = m.chain.cap.downside(subset, alternative)
                assert all(a is b for a, b in zip(subset, adverse, strict=True))
                rows, tapes[label] = m.src.pack_rows(subset, evidence.keys(), market, grid)
                for row in rows:
                    prior = evidence[row["event"]]
                    assert all(row[k] == prior[k] for k in ("symbol", "model", "i", "last"))
                    row["sign"] = prior["sign"]
                data[label] = rows
            (folder/f"{name}.gz").write_bytes(m.c.pack(data))
            np.savez(folder/f"{name}.npz", **tapes)
            print("verified", name, flush=True)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"result.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

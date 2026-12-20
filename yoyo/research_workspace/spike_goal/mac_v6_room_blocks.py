"""Attribute archived room-screen differences on disjoint occupation intervals.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_room_blocks <directory>
Exit-dependent intervals are for post hoc reconciliation only. No strategy
may use their boundaries. All sizing and signed receipts are unchanged.
"""
from collections import Counter
import gzip
from hashlib import sha256
import json
from math import fsum, isclose, prod
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_room_grid as panel

m, h = panel.m, panel.h
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_room_blocks"
SOURCE = m.p.ROOT/"exp-spike-mac-v6-room-grid-okx26-20261220-v1"/"okx26-mac-v6-room-grid.json.gz"
SHA = "8aa620bab998cdffd044231ac06f9db18134eb6a3bb858bfe696e00099f72f4d"


def partitions(rows):
    """Include every possible reservation, even if unpaid or later rejected."""
    groups, end = [], -1
    for row in rows:
        assert 0 <= row["i"] < row["last"]
        if row["i"] > end:
            groups.append([])
        elif row["i"] < groups[-1][-1]["i"]:
            raise ValueError("Rows must be in native admission order")
        groups[-1].append(row)
        end = max(end, row["last"])
    return groups


def decompose(rows, old, new, removed):
    """Screen minus original, normalized to the same capital at the flat boundary."""
    pnl = {r["event"]: r["pnl"]["net"] for r in rows}
    assert removed <= pnl.keys() and not removed.intersection(new)
    common = new.keys() & old.keys()
    direct = -fsum(old[k]*pnl[k] for k in sorted(old.keys() & removed))
    sizing = fsum((new[k]-old[k])*pnl[k] for k in sorted(common))
    added = fsum(new[k]*pnl[k] for k in sorted(new.keys()-old.keys()))
    lost = -fsum(old[k]*pnl[k] for k in sorted(old.keys()-new.keys()-removed))
    def wins(orders):
        return sum(pnl[k] > 0 for k in orders)
    return dict(direct=direct, sizing=sizing, added=added, lost=lost,
                delta_trades=len(new)-len(old), delta_wins=wins(new)-wins(old),
                added_count=len(new.keys()-old.keys()), lost_count=len(old.keys()-new.keys()-removed))


def component(rows, tape, size, key, config):
    removed = {v["event"] for v in rows if not v["keep"]}
    kept = [v for v in rows if v["keep"]]
    fraction = key.split("@")[0]

    def book(group, checks=None):
        nav, _, fills, states = m.weights(group, tape, size, *config, observer=checks, variant=fraction)
        assert len(states) == len(group) and nav[0] == m.c.CAPITAL and nav.min() > 0
        return float(nav[-1]), {v["event"]: v["risk"] for v in fills}, states

    checks = []
    before, x, states = book(rows, checks)
    after, y, _ = book(kept)
    effects = decompose(rows, x, y, removed)
    assert isclose(after-before, fsum(effects[k] for k in ("direct", "sizing", "added", "lost")), abs_tol=1.e-6)
    decisions = iter(checks)
    evidence = {}
    for r in rows:
        k = r["event"]
        if states[k] in ("funded", "budget"):
            quote, risk = next(decisions)
            assert quote["price"] == r["price"] and x.get(k, 0.) == risk
            if k in removed:
                evidence[k] = dict(status=states[k], risk=risk, equity=quote["equity"],
                                   reserved=quote["reserved"], nominal=quote["nominal"])
        elif k in removed:
            evidence[k] = dict(status=states[k])
    assert next(decisions, None) is None and evidence.keys() == removed
    return dict(effects, ratio=after/before, before=before, after=after, decisions=evidence)


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    with np.load(folder/"tapes.npz", allow_pickle=False) as tapes:
        specs = json.loads(gzip.decompress((folder/"specs.gz").read_bytes()))
        configs = list(h.grid_keys().items())
        assert len(configs) == 800
        output = {}
        for token, rows in specs.items():
            tape = tapes[token]
            size = max(r["last"] for r in rows)+1
            values = output[token] = {}

            def apply(_, number):
                key, config = configs[int(number)]
                assert key not in values
                item = values[key] = component(rows, tape, size, key, config)
                return np.asarray([[item["ratio"]]])

            indicator = vbt.IndicatorFactory(input_names=["block"], param_names=["account"],
                                             output_names=["ratio"]).from_apply_func(apply)
            frame = indicator.run(pd.Series([size]), list(range(len(configs)))).ratio
            assert list(frame.columns) == list(range(len(configs)))
            np.testing.assert_array_equal(frame.iloc[0].to_numpy(), [values[k]["ratio"] for k, _ in configs])
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    (folder/"output.gz").write_bytes(m.c.pack(dict(runtime=runtime, blocks=output)))


def encode(group, tape, proof):
    """Shift local indices, retaining every original receipt, price and ordering."""
    first = group[0]["i"]-1
    rows, parts, offset = [], [], 0
    for r in group:
        i, last, at = r["i"], r["last"], r["offset"]
        rows.append(dict(r, i=i-first, last=last-first, offset=offset, keep=proof[r["event"]]["keep"]))
        if r["payer"]:
            chunk = tape[at:at+last-i+1]
            assert len(chunk) == last-i+1 and chunk[-1, 1] == chunk[-1, 2] == 0
            parts.append(chunk)
            offset += len(chunk)
    local = np.vstack(parts) if parts else tape[:0]
    token = sha256(m.c.pack(rows)+local.tobytes()).hexdigest()
    return token, rows, local


def prepare(book, market, grid, selection, specs, tapes):
    clocks = selection["clocks"]
    groups = dict(m.chain.cc.groups([t for t in book["tickets"] if t["event"] in clocks["all"]["proof"]]))
    h.prior.early.paired(groups)
    result = {}
    for label in h.CLOCKS:
        proof = clocks[label]["proof"]
        paid = set(clocks[label]["paid"])
        items = groups[label]
        assert {t["event"] for t in items} == proof.keys() and len(items) == len(proof)
        assert paid <= proof.keys()
        for t in items:
            v = proof[t["event"]]
            assert v["time"] == t["time"] and v["symbol"] == t["symbol"]
            assert float(v["message"]["price"]) == t["price"]
        rows, tape = m.src.pack_rows(items, paid, market, grid)
        chunks, affected = partitions(rows), []
        for chunk in chunks:
            dropped = [r["event"] for r in chunk if not proof[r["event"]]["keep"]]
            if not dropped:
                continue
            token, local, segment = encode(chunk, tape, proof)
            if token in specs:
                assert specs[token] == local and np.array_equal(segment, tapes[token])
            else:
                specs[token], tapes[token] = local, segment
            affected.append(dict(token=token, start=grid[chunk[0]["i"]], end=grid[max(v["last"] for v in chunk)],
                                 dropped=dropped))
        assert sum(len(a["dropped"]) for a in affected) == sum(not v["keep"] for v in proof.values())
        result[label] = dict(partitions=len(chunks), affected=affected)
    return result


def reconcile(before, after, pieces):
    """Flat boundaries cancel unchanged growth. Verify against full archived outcomes."""
    assert before.keys() == after.keys() and all(a.keys() == after.keys() for a in pieces)
    errors, signs = [], Counter()
    for key, a in before.items():
        b = after[key]
        assert not a["insolvent"] and not b["insolvent"] and min(a["end"], b["end"]) > 0
        assert (a["slots"], a["scale"]) == (b["slots"], b["scale"])
        ratio = prod(block[key]["ratio"] for block in pieces)
        error = abs(ratio-b["end"]/a["end"])
        assert error < 1.e-9, (key, error)
        errors.append(error)
        for k in ("trades", "win"):
            field = "delta_trades" if k == "trades" else "delta_wins"
            assert b[k]-a[k] == sum(block[key][field] for block in pieces)
        direction = "better" if b["end"] > a["end"]+1.e-6 else "worse" if b["end"] < a["end"]-1.e-6 else "same"
        signs[direction] += 1
    return dict(count=len(errors), worst_error=max(errors), signs=dict(signs))


def main(root):
    target = root/"okx26-mac-v6-room-blocks.json.gz"
    if target.exists():
        raise FileExistsError(target)
    grid_result = m.p.archive(SOURCE, SHA)
    cache = m.p.archive(panel.SOURCE, panel.SHA)
    old = m.p.archive(panel.ORIGINAL, panel.DIGEST)
    original = {**old["periods"], **m.p.archive(h.verify.FILE, h.verify.DIGEST)["periods"]}
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    for key in ("risk", "versions", "costs"):
        assert result[key] == grid_result[key] == cache[key] == old[key]
    assert grid_result["windows"] == cache["windows"] == old["windows"]
    assert grid_result["runtime"] == old["runtime"] == cache["runtime"]
    for file in map(Path, (m.__file__, m.src.__file__, m.c.__file__, panel.__file__, h.__file__)):
        assert grid_result["sources"][file.name] == m.o.sha(file)
    sources = dict(grid_result["sources"])
    sources[Path(__file__).name] = m.o.sha(Path(__file__))
    result.update(sources=sources, windows=cache["windows"], inputs=[*grid_result["inputs"], SHA])
    specs, tapes = {}, {}
    for name in h.NAMES:
        if name == h.prior.NAME:
            _, (book, market, grid, _, _) = h.prior.source.earlier()
        else:
            raw, _, broad, market, grid = start(name)
            book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
        assert [grid[288], grid[-1]] == result["windows"][name]
        result["periods"][name] = prepare(book, market, grid, cache["selection"][name], specs, tapes)
        print("prepared", name, len(specs), flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder/"specs.gz").write_bytes(m.c.pack(specs))
        np.savez(folder/"tapes.npz", **tapes)
        subprocess.run([m.src.VBT, "-m", MODULE, "--blocks", folder], check=True)
        output = json.loads(gzip.decompress((folder/"output.gz").read_bytes()))
        assert output["runtime"] == grid_result["runtime"]
    result.update(output, specs=specs)
    for n, period in result["periods"].items():
        for label, data in period.items():
            pieces = [result["blocks"][v["token"]] for v in data["affected"]]
            data["check"] = reconcile(original[n][label], grid_result["periods"][n][label], pieces)
            print(n, label, data["check"], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--blocks":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

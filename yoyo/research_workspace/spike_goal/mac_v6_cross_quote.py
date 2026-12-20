"""Require an existing weekly cross still to hold at its native delayed quote.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_cross_quote <directory>
Only the unchanged quote and earlier weekly evidence are visible. No later
market observation, cost estimate, occupancy or realized receipt is an input.
"""
import gzip
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_v6_cross_boundary as boundary
from . import mac_v6_week_cross_paid as paid

m, cross = paid.m, paid.cross
RULE = m.RULE.with_name("MacCrossQuote.swift")
SOURCE = m.p.ROOT/"exp-spike-mac-v6-cross-boundary-okx26-20261220-v1"/"okx26-mac-v6-cross-boundary.json.gz"
SHA = "b5684857859ba898770761048f2f7448a3d7a4fc9b7691891a920ab3eb3d5f85"


def build(folder):
    exe = folder/"quote"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return cross.build(folder), exe


def keep(request):
    """Compare the same reference with the unslipped M5 quote one close after confirmation."""
    side, price, ref = request["side"], request["price"], request["reference"]
    if side not in (-1, 1) or request["time"] != request["signal"]+m.o.FIVE:
        raise ValueError("Expected an exact native quote and direction")
    if not all(isfinite(x) and x > 0 for x in (price, ref)):
        raise ValueError("Invalid quote or reference")
    return side*(price-ref) > 0


def reconcile(old, recent, invited):
    assert old["failures"].keys() == recent["proof"].keys()
    assert not old["proof"].keys() & recent["proof"].keys()
    proof = {**old["proof"], **recent["proof"]}
    assert proof.keys() == {k for k, r in invited.items() if r["supplement"]}
    return proof


def inspect_quotes(proof, verified, items, grid, market, exe):
    index = {t["event"]: t for t in items if not t["draw"]}
    assert proof.keys() == index.keys()
    requests, output = [], {}
    for k, v in proof.items():
        if not v["supplement"]:
            output[k] = dict(v, cross=False)
            continue
        t, native = index[k], verified[k]
        i, symbol = t["i"], t["symbol"]
        assert dict(native["crossing"], symbol=symbol) == v
        assert t["side"] == v["side"] and t["time"] == grid[i] == native["quote"]
        assert t["price"] == native["price"] == market[symbol][0][i]
        q = dict(signal=v["signal"], time=int(grid[i]), side=v["side"], price=t["price"], reference=v["reference"])
        requests.append(q)
        output[k] = dict(v, cross=True, delayed=q, supplement=keep(q))
    flags = [v["supplement"] for v in output.values() if v["cross"]]
    for count in (len(flags)//2, len(flags)):
        raw = json.dumps(requests[:count], allow_nan=False).encode()
        assert json.loads(subprocess.check_output([exe], input=raw)) == flags[:count]
    return output, len(flags), sum(flags)


def main(root):
    target = root/"okx26-mac-v6-cross-quote.json.gz"
    if target.exists():
        raise FileExistsError(target)
    original = m.p.archive(paid.SOURCE, paid.SHA)
    first = m.p.archive(boundary.SOURCE, boundary.SHA)
    recovered = m.p.archive(SOURCE, SHA)
    assert original["windows"] == first["windows"] == recovered["windows"]
    assert original["swift_version"] == first["swift_version"] == recovered["swift_version"]
    by_start = {v[0]: k for k, v in original["windows"].items()}

    def observe(inputs, bars, exes):
        prior, exe = exes
        proof, detail = cross.observe(inputs, bars, prior)
        _, book, market, grid, *_ = inputs
        n = by_start[int(grid[288])]
        ref = original["invitations"][n]
        assert proof == ref["evidence"] and detail == ref["detail"]
        verified = reconcile(first["periods"][n], recovered["periods"][n], proof)
        result, offered, kept = inspect_quotes(proof, verified, book["tickets"], grid, market, exe)
        return result, dict(detail, offered=offered, withheld=offered-kept)

    paths = [__file__, RULE, cross.__file__, cross.RULE, cross.history.__file__, cross.history.past.__file__]
    with tempfile.TemporaryDirectory() as tmp:
        partial = Path(tmp)/"result.gz"
        cross.core.generate(partial, cross.PREFIX, build, observe, paths)
        result = json.loads(gzip.decompress(partial.read_bytes()))
    for k in ("risk", "costs", "versions", "windows", "locked", "swift_version", "stress_bars"):
        assert result[k] == original[k]
    assert all(result["sources"][k] == v for k, v in original["sources"].items())
    result["inputs"].extend([paid.SHA, boundary.SHA, SHA])
    for n, after in result["invitations"].items():
        before = original["invitations"][n]
        allowed = {cross.PREFIX+k for k, v in after["evidence"].items() if v["supplement"]}
        assert {k: v for k, v in before["proof"].items() if k in allowed} == after["proof"]
        assert after["route"]["copies"] == {k: v for k, v in before["route"]["copies"].items() if k in allowed}
        assert not after["route"]["aliases"]
        for label, output in result["periods"][n].items():
            ref = original["periods"][n][label]
            assert all(output[k] == ref[k] for k in ("base_end", "base_dd", "base_audit"))
            a, b = ref["chronological"], output["chronological"]
            assert all(k in allowed for k in b["states"] if k.startswith(cross.PREFIX))
            output["cross"] = {k: a[k] for k in ("end", "max_dd", "win", "trades", "direct", "components")}
            output["movement"] = cross.core.week.prior.movement(a, b)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

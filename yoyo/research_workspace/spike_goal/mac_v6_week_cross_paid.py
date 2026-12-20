"""Withhold only non-paying additions to the Mac weekly cross experiment.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_week_cross_paid <directory>
Match the historical cross evidence before applying the existing strictly
prior settlement predicate. Keep the same offer IDs for simultaneous ties.
"""
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_v6_week_cross as cross

m, core = cross.m, cross.core
payer = m.policy.shadow.payer
SOURCE = m.p.ROOT/"exp-spike-mac-v6-week-cross-okx26-20261220-v1"/"okx26-mac-v6-week-cross.json.gz"
SHA = "e6c90cd63d0885bc09fe21890783c9d883d535a9fc41f096783353f8db8ed47d"


def build(folder):
    return cross.build(folder), payer.build(folder)


def filter_invites(evidence, gates, paid):
    """Only the pre-confirmation eligibility label, never the realized allocation."""
    assert evidence.keys() == gates.keys() and paid <= gates.keys()
    result = {}
    for k, row in evidence.items():
        v = gates[k]
        assert (v["signal"], v["side"], v["symbol"]) == (row["signal"], row["side"], row["symbol"])
        assert (v["settlement"] == 0 and v["rate"] is None) or 0 < v["settlement"] < row["signal"]
        assert (k in paid) == v["keep"]
        result[k] = dict(row, cross=row["supplement"], payer=v["keep"], supplement=row["supplement"] and k in paid)
    return result


def same_supply(before, after):
    """Guard against accidental reordering by alias, prefix, de-duplication or coin selection."""
    a, b = before["proof"], after["proof"]
    expected = {k: v for k, v in a.items() if v["funding"]["keep"]}
    assert b == expected and before["eligible"] == after["eligible"]
    assert before["added_paid"] == after["added_paid"] == after["added_ranked"]
    rejected = sorted(k for k, v in a.items() if k not in b and v["choice"]["allowed"])
    assert len(rejected) == before["ranked"]-after["ranked"]
    return rejected


def main(root):
    target = root/"okx26-mac-v6-week-cross-paid.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(SOURCE, SHA)
    by_start = {v[0]: k for k, v in old["windows"].items()}
    assert len(by_start) == len(old["windows"])

    def observe(inputs, bars, executables):
        exe, payment = executables
        proof, detail = cross.observe(inputs, bars, exe)
        n = by_start[int(inputs[3][288])]
        assert proof == old["invitations"][n]["evidence"] and detail == old["invitations"][n]["detail"]
        gates = inputs[5]
        paid = m.policy.shadow.labels(inputs[1], gates)
        records = filter_invites(proof, gates, paid)
        active = [k for k, r in records.items() if r["cross"]]
        messages = [{f: gates[k][f] for f in ("side", "signal", "settlement", "rate")} for k in active]
        flags = [k in paid for k in active]
        for length in (len(active)//2, len(active)):
            raw = json.dumps(messages[:length], allow_nan=False).encode()
            assert json.loads(subprocess.check_output([payment], input=raw)) == flags[:length]
        return records, dict(detail, offered=len(active), withheld=len(active)-sum(flags))

    paths = [__file__, cross.__file__, cross.RULE, cross.history.__file__, cross.history.past.__file__,
             payer.__file__, payer.RULE]
    with tempfile.TemporaryDirectory() as temp:
        partial = Path(temp)/"results.gz"
        core.generate(partial, cross.PREFIX, build, observe, paths)
        result = json.loads(gzip.decompress(partial.read_bytes()))
    for key in ("risk", "costs", "versions", "windows", "locked", "swift_version", "stress_bars"):
        assert result[key] == old[key]
    assert all(result["sources"][k] == v for k, v in old["sources"].items())
    result["inputs"].append(SHA)
    for n, spec in result["invitations"].items():
        removed = same_supply(old["invitations"][n], spec)
        spec["withheld_ranked"] = removed
        for label, output in result["periods"][n].items():
            ref = old["periods"][n][label]
            assert all(output[k] == ref[k] for k in ("base_end", "base_dd", "base_audit"))
            before, after = ref["chronological"], output["chronological"]
            assert not set(removed).intersection(t["event"] for t in before["orders"]+after["orders"])
            output["cross"] = {k: before[k] for k in ("end", "max_dd", "win", "trades", "direct", "components")}
            output["movement"] = core.week.prior.movement(before, after)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

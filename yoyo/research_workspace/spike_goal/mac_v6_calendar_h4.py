"""Resolve only the two missing H4 routes from the original prior-window packets.

.venv/bin/python -m yoyo.research_workspace.spike_goal.mac_v6_calendar_h4 <directory>
The original desk ledger separates H4 structural publications from standing V3.
Preserve the first audit and never replace a failed timing or contract comparison.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_backward_receipts as receipts
from . import mac_v6_calendar_prefix as audit

FIRST = "77c4d1464d5f49ac98ee1b40178b662e98e86fb6fc8e084f147a7ea9f4551f3e"


def missing(periods):
    jobs = []
    for n, period in periods.items():
        for key, err in period["failures"].items():
            if (n != "prior" or not key.startswith("Seat/H4Struct/") or key in period["proof"]
                    or err["error"] != "ValueError" or err["cached"]
                    or err["detail"] != f"Source count 0 for H4 and {key}"):
                raise ValueError(f"Not a missing prior H4 source: {n} {key}")
            jobs.append(key)
    return jobs


def main(root):
    target = root/"okx26-mac-v6-calendar-h4.json.gz"
    if target.exists():
        raise FileExistsError(target)
    p, check, ref, o = audit.p, audit.check, audit.ref, audit.o
    first = p.archive(root/"okx26-mac-v6-calendar-prefix.json.gz", FIRST)
    ledger = p.archive(check.context.SOURCE, check.context.SHA)
    identity = p.archive(check.IDENTITY, check.DIGEST)
    keys = missing(first["periods"])
    assert len(keys) == 2 and check.context.SHA in first["inputs"]
    assert identity["windows"]["prior"] == first["windows"]["prior"] == ledger["windows"]["prior"]
    build, fw, paper = o.load_adapter()
    assert ledger["minimum_stop"] == paper.MIN_STOP_FRACTION == first["minimum_stop"]
    assert first["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    files = map(Path, (__file__, audit.__file__, receipts.__file__, audit.prior.__file__, ref.__file__,
                       check.__file__, ref.radar.__file__, receipts.four.signal.__file__, fw.__file__))
    sources = {f.name: o.sha(f) for f in files}
    assert all(first["sources"][k] == sources[k] for k in first["sources"].keys() & sources.keys())
    packets = receipts.four_rows(ledger)
    assert len(packets) == len(ledger["batches"])
    batches = []
    for b, packet in zip(ledger["batches"], packets):
        assert b["period"] == packet["period"] == "prior"
        assert [ref.h.four.trim(r) for r in packet["rows"]] == b["four"]
        batches.append(dict(b, rows=packet["rows"]))
    feed = dict(native=ledger["native"][1], batches=batches)
    proof = {}
    with tempfile.TemporaryDirectory() as tmp:
        exe = ref.compile_branch(build, Path(tmp), ref.H4, feed)
        for key in keys:
            offer = identity["periods"]["prior"]["calendar"][key]
            task = audit.prior.route("prior", key, offer, {ref.H4: feed})
            minimum = ledger["minimum_stop"]
            proof[key] = audit.resolve("prior", key, offer, task, minimum, {},
                                       lambda: audit.prior.rebuild(fw, exe, task, minimum))
    assert set(proof) | first["periods"]["prior"]["proof"].keys() == identity["periods"]["prior"]["calendar"].keys()
    result = dict(inputs=[FIRST, check.context.SHA, check.DIGEST], sources=sources, period="prior",
                  native=feed["native"], proof=proof, swift_version=first["swift_version"])
    with target.open("xb") as stream:
        stream.write(audit.prior.m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

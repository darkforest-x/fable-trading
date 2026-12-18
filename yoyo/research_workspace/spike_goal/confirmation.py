"""Add both-side range confirmation and native sweep tags without changing prior decisions.

.venv/bin/python -m yoyo.research_workspace.spike_goal.confirmation <directory>
"""
import sys
from pathlib import Path

from . import capital as c
from . import peers as p
from . import radar
from . import radar_capital as cap

BASE = p.ROOT / "exp-spike-radar-range-okx26-20261219-v1"
PREVIOUS = "be2d17b3f5c693cd1f60188c0593a148153487c1e0f44a87125ae8f2d075c1a1"
BOTH = "V4.2-both"


def verify(inputs, new):
    assert len(inputs["batches"]) == len(new["batches"])
    for a, b in zip(inputs["batches"], new["batches"]):
        for key in ("week", "period", "start", "cutoff", "expires", "missing", "prefix_check",
                    "prefix_sha", "feed_sha"):
            assert a.get(key) == b.get(key)
        assert a["clocks"] == {k: v for k, v in b["clocks"].items() if not k.startswith(BOTH+"/")}
        original = [{k: v for k, v in row.items() if k != "swept"} for row in b["rows"] if row["arm"] != BOTH]
        assert original == a["rows"]
        for row in b["rows"]:
            assert type(row["swept"]) is bool
            if row["swept"]:
                assert row["model"] in ("M1-C", "M1-D")


def main(path):
    out = path / "okx26-confirmation.json.gz"
    if out.exists():
        raise FileExistsError(out)
    reference = p.archive(BASE / "okx26-radar.json.gz", cap.RADAR)
    new = radar.run(compare=True)
    verify(reference, new)
    new.update(reference=cap.RADAR, ledger=PREVIOUS)
    payload = c.pack(new)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

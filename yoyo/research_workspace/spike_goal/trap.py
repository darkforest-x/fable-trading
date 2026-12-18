"""Record native M2-D warning plans in a separate offline replay. No desk permission change.

.venv/bin/python -m yoyo.research_workspace.spike_goal.trap <directory>
"""
import sys
from pathlib import Path

from . import capital as c
from . import confirmation_capital as cc
from . import peers as p
from . import radar
from . import radar_protected as rp


def verify(base, extra):
    assert len(base["batches"]) == len(extra["batches"])
    for prior, batch in zip(base["batches"], extra["batches"]):
        original = [r for r in batch["rows"] if r["model"] != "M2-D"]
        assert dict(batch, rows=original) == prior
        for row in batch["rows"]:
            if row["model"] != "M2-D":
                continue
            assert row["side"] == -1
            if "levels" in row:
                assert row["msb"] == row["t"] and row["plan_time"] == row["t"] - radar.HOUR
                assert row["entry_time"] == row["t"] + radar.o.FIVE
                assert row["levels"] == [row["stop"], row["target"], row["target"]]
                assert row["stop"] > row["entry"] > row["target"]


def main(path):
    out = path / "okx26-radar-trap.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prior = p.archive(rp.BOTH.parent / "okx26-confirmation.json.gz", cc.FEED)
    feed = radar.run(compare=True, traps=True)
    verify(prior, feed)
    result = dict(reference=cc.FEED, sources=feed["sources"], windows=feed["windows"],
                  batches=[dict(b, rows=[r for r in b["rows"] if r["model"] == "M2-D"])
                           for b in feed["batches"]])
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

"""Retrieve realized funding for additional peers in the archived OKX26 scan.

.venv/bin/python -m yoyo.research_workspace.spike_goal.peers <output directory>
"""
import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import capital as c
from . import funding as f
from . import observe as obs

ROOT = obs.ROOT / "experiments/active"
BASE = ROOT / "exp-spike-m1m4-okx5-capital-20261219-v1"
REVIEWS = ROOT / "exp-spike-m1m4-capacity-okx26-20261219-v1/okx26-capacity.json.gz"
INPUTS = {"reviews": "d7b2b301339c4c5417638e5ecb7275a51cc03f5e9adf6337c30ecdd6b64b885b",
          "capital": "a07881a8e37fa49d3309378e19ce82fdcbf669413ae9e8d72dfb5cffef8e7cfa",
          "prior_funding": c.FILES["funding"]}
DAY = 86400000


def archive(path, expected):
    if obs.sha(path) != expected:
        raise ValueError(f"Archive mismatch: {path.name}")
    with gzip.open(path) as stream:
        return json.load(stream)


def ready(first):
    """Allow a continuous day for volatility and the preceding return before matching."""
    return (first + 289 * obs.FIVE + DAY - 1) // DAY * DAY


def main(path):
    out = path / "okx26-funding.json.gz"
    if out.exists():
        raise FileExistsError(out)
    d = archive(REVIEWS, INPUTS["reviews"])
    prior = c.read(BASE, "funding")["data"]
    extra = [s for s in d["symbols"][1:] if s not in prior]
    assert len(extra) == 20

    def job(s):
        start = max(obs.PERIODS["preceding"][0], ready(d["first"][s]["5m"]))
        data = f.load_span(s, start, obs.PERIODS["primary"][1])
        print(s, start, len(data["ticks"]), flush=True)
        return data

    with ThreadPoolExecutor(max_workers=4) as pool:
        added = dict(zip(extra, pool.map(job, extra)))
    result = dict(created=datetime.now(timezone.utc).isoformat(), inputs=INPUTS, added=added)
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

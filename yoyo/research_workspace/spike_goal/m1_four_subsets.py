"""Attribute filled PnL versus genuinely freeing slots in both locked M1 paths.

Run once on the paid 82-swap receipts. Candidate membership, never realized
trade sign, is the sole switch. Earlier and later half start at par.
"""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

from . import m1_four_joint as j

f, b, r, o, c = j.f, j.b, j.r, j.o, j.c
ROOT = f.ROOT.parent / "exp-spike-m1-four-subsets-okx82-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1_four_subsets"
write_csv = r.scoped(b.csvout, ROOT=ROOT)
send = r.scoped(b.send, MODULE=MODULE)


def subsets(policy):
    return {
        "".join(names): {k: policy[k] for k in names}
        for i in range(1, len(policy) + 1)
        for names in combinations(sorted(policy), i)
    }


def reduced(stats):
    return {k: v for k, v in stats.items() if k not in ("monthly", "skips")}


def run(old, extra):
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parent_hash"] == o.sha(j.ROOT / "summary.json")
    p = json.loads((j.ROOT / "summary.json").read_text())
    assert b.engines() == p["versions"]
    assert all(o.sha(j.ROOT / k) == v for k, v in p["files"].items())
    base = json.loads((f.ROOT / "summary.json").read_text())
    assert p["parent"] == o.sha(f.ROOT / "summary.json")
    assert all(o.sha(f.ROOT / k) == v for k, v in base["files"].items())
    plans = {
        "locked": subsets(p["selected"]["profit"]),
        "refit": subsets(p["insample"]["profit"]),
    }
    pinned = f.read("okx82-expanded-records.json.gz")["features"]
    parts = b.old_parts()[0]
    other = b.prior.groups()
    _, wk = b.ranks()
    full = {}
    result = {}
    for n in f.HALVES:
        part = [*parts[n], b.expanded(n), *other[n][1:]]
        frame, _ = b.frame(part, old, extra[n], wk)
        for k, feature in frame[3].items():
            assert feature == {a: v for a, v in pinned[k].items() if a != "rules"}
            feature["rules"] = pinned[k]["rules"]
        full[n] = frame
    rows = []
    for period, frames in (
        ("first", {j.FIRST: full[j.FIRST]}),
        ("later", {j.LAST: full[j.LAST]}),
        ("annual", full),
    ):
        cache = {}
        result[period] = {}
        for label, options in plans.items():
            scores = {}
            for tag, policy in options.items():
                key = tuple(sorted(policy.items()))
                if key not in cache:
                    cache[key] = b.assess(frames, policy, True)[:2]
                record, accounts = cache[key]
                scores[tag] = record
                if period == "annual" and tag == "D":
                    trades, _ = b.ledger(
                        frames,
                        accounts,
                        record,
                        {
                            g: {"net": record["net" if g == "all" else g]}
                            for g in b.KEYS
                        },
                    )
                    write_csv(label + "-D", trades)
                rows.append(
                    dict(period=period, path=label, models=tag, **reduced(record))
                )
            result[period][label] = scores
            if label == "locked" or period == "annual":
                check = p["periods"][period if label == "locked" else "insample"][
                    "profit"
                ]
                assert scores["ABCD"] == check["stats"]
                for name in b.MODELS:
                    observed = scores[b.MODELS.replace(name, "")]
                    original = check["without"][name]
                    assert observed.keys() - original.keys() == {
                        "peak",
                        "trough",
                        "maximum_exposure",
                        "matched_trades",
                        "monthly",
                        "skips",
                    }
                    assert {k: observed[k] for k in original} == original
        if period == "first":
            picks = {
                mode: b.select(result[period]["locked"], mode == "win65")
                for mode in ("profit", "win65")
            }
    write_csv("subsets", rows)
    out = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "versions": p["versions"],
        "vectorbt": p["vectorbt"],
        "parent": cfg["parent_hash"],
        "earlier_choices": picks,
        "periods": result,
        "sources": {
            q.name: o.sha(q)
            for q in map(
                Path, (__file__, j.__file__, b.__file__, f.__file__, c.__file__)
            )
        },
        "files": {
            q.name: o.sha(q)
            for q in [ROOT / "config.json", *sorted(ROOT.glob("okx82-*"))]
        },
        "training_eligible": False,
        "production_eligible": False,
    }
    filename = ROOT / "summary.json"
    out = json.loads(gzip.decompress(c.pack(out)))
    if filename.exists():
        saved = json.loads(filename.read_text())
        assert all(
            saved[k] == v for k, v in out.items() if k not in ("code", "created_utc")
        )
    else:
        filename.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["evaluate"]:
        r.scoped(b.receive, complete=run)()
    else:
        send(f.restore_marks(), f.restore())

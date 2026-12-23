"""Repeat the shared calendar-week inference including both own-turnover signs."""

from __future__ import annotations

import json

from . import m1d_common_weeks as common
from . import m1d_own_turnover as rv

ROOT = rv.ROOT.parent / "exp-spike-m1d-turnover-joint-okx60-20261223-v1"
PARENTS = (*common.PARENTS, rv)


def config():
    cfg = rv.r.scoped(common.config, ROOT=ROOT, PARENTS=PARENTS)()
    original = common.config()
    assert common.sha(common.ROOT / "summary.json") == cfg["baseline"]
    for k in (
        "seed",
        "draws",
        "estimands",
        "blocks",
        "level",
        "start_week",
        "end_week_inclusive",
    ):
        assert cfg[k] == original[k]
    assert cfg["arms"] == original["arms"] + list(rv.CANDIDATES)
    return cfg


def series(cfg):
    """Append turnover counts, checking equality of every week for the previous rules."""
    weeks, data, stats, events = rv.r.scoped(common.series, PARENTS=PARENTS)(cfg)
    old = rv.w.feed.archived(common.ROOT, "okx60-weekly.json.gz")
    assert old["weeks"] == weeks
    assert old["labels"] == cfg["arms"][:-2]
    assert old["sums_and_counts"] == data[:, :-2].tolist()
    return weeks, data, stats, events


def run():
    rv.r.scoped(
        common.run, ROOT=ROOT, series=series, config=config, __file__=__file__
    )()
    old = json.loads((common.ROOT / "summary.json").read_text())
    out = json.loads((ROOT / "summary.json").read_text())
    assert out["indices_sha"] == old["indices_sha"]
    for key, item in out["results"].items():
        prev = old["results"][key]
        assert item["critical"] >= prev["critical"] - 1e-12
        for tag, measures in prev["measures"].items():
            for label, v in measures.items():
                z = item["measures"][tag][label]
                assert z["point"] == v["point"]
                assert abs(z["single_lower"] - v["single_lower"]) < 1e-12
                assert z["joint_lower"] <= v["joint_lower"] + 1e-12


if __name__ == "__main__":
    run()

"""Disjoint-universe attribution for the two locked M1-D filters.

Partition only after ranking the entire roster. No within-group top-up or
selection. Restore both original paid ledgers and all matched controls.
"""

from __future__ import annotations

import gzip
import json
import sys
from types import SimpleNamespace

from . import m1d_m5_paths as v

e, w, h, r, o = v.e, v.w, v.h, v.r, v.o
ROOT = v.ROOT.parent / "exp-spike-m1d-roster-transfer-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_roster_transfer"
LABELS = ("prior20", "held20", "prior_old", "prior_other", "held_old", "held_other")


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["summary"] == o.sha(v.ROOT / "summary.json")
    assert cfg["parent"] == v.ROOT.name and tuple(cfg["arms"]) == LABELS
    parent = v.config()
    for k in ("fixed", "risk", "controls", "costs", "gate", "dates_utc_exclusive"):
        assert parent[k] == cfg[k]
    origin = w.feed.config()
    assert all(origin[k] == members for k, members in cfg["symbols"].items())
    return cfg


def partition(tags, symbol, source):
    """Original combined ranks are unchanged for all trades, including new listings."""
    groups = [name for name, members in source.items() if symbol in members]
    if len(groups) != 1:
        raise ValueError("Every named instrument must have exactly one origin")
    side = groups[0]
    base = [arm for arm in e.q.ARMS if arm in tags]
    return base + [tag.removesuffix("20") + "_" + side for tag in base]


def masks(paths, events, saved):
    doc = w.feed.archived(v.ROOT, "okx60-accounts.json.gz")
    assert doc["subbars"] == paths and doc["events"] == events
    assert paths.keys() == events.keys() == saved.keys()
    lookup = config()["symbols"]
    out = {}
    for key, tags in saved.items():
        actual = [k for k in e.q.ARMS if k in doc["record"]["gates"][key]]
        assert actual == [k for k in e.q.ARMS if k in tags]
        out[key] = partition(actual, events[key]["symbol"], lookup)
    return doc["record"]["version"], out, paths


def evaluation(frames, gating):
    result, record, groups, curves = r.scoped(w.evaluate, LABELS=LABELS)(frames, gating)
    calc = r.scoped(h.summarize, ARMS=LABELS)
    split = {}
    for label, names in (
        ("first24", tuple(groups)[:4]),
        ("later30", tuple(groups)[4:]),
    ):
        split[label] = calc(names, groups, record["accounts"], curves)
    for panel in [result, *split.values()]:
        for stem in ("prior", "held"):
            baseline = panel[stem + "20"]
            assert baseline["signals"] == sum(
                panel[stem + "_" + group]["signals"] for group in ("old", "other")
            )
    h.save(ROOT / "okx60-origins.json.gz", split)
    return result, record, groups, curves


def settle(payload):
    proxy = SimpleNamespace(**dict(vars(w), evaluate=evaluation))

    def export(records, groups, results, tag, info, family):
        for label in LABELS[2:]:
            r.scoped(w.export, ROOT=ROOT)(records, groups, results, label, info, family)

    proxy.export = export
    r.scoped(
        e.settle,
        ROOT=ROOT,
        config=config,
        masks=masks,
        w=proxy,
        ARMS=LABELS,
        __file__=__file__,
    )(payload)


def pay(cache):
    r.scoped(e.z.pay, MODULE=MODULE)(cache)


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pairs = {"early_" + k: v for k, v in e.u.earlier().items()}
        pairs.update(e.q.earlier())
        pairs.update(e.a.existing())
        pay(w.feed.fetch_slices(pairs, w.d.audit.base.History()))

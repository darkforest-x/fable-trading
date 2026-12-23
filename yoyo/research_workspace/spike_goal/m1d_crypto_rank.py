"""Isolate the listing category without changing the already paid trades."""

from __future__ import annotations

import gzip
import json
import sys

from . import m1d_listed_rank as li

t, o, r, w = li.t, li.o, li.t.r, li.w
ROOT = li.ROOT.parent / "exp-spike-m1d-crypto-rank-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_crypto_rank"
CATEGORIES = ROOT / "okx60-categories.json.gz"


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert (
        cfg["summary"] == o.sha(li.ROOT / "summary.json")
        and cfg["parent"] == li.ROOT.name
    )
    parent = li.config()
    for key in (
        "fixed",
        "risk",
        "symbols",
        "costs",
        "gate",
        "controls",
        "arms",
        "dates_utc_exclusive",
        "listing",
        "turnover",
    ):
        assert parent[key] == cfg[key]
    return cfg


def freeze(rows):
    """Only IDs and category codes are saved. Require identical listing timestamps."""
    names = li.read_input()["names"]
    assert {v["instId"]: int(v["listTime"]) for v in rows} == names
    labels = {v["instId"]: v["instCategory"] for v in rows}
    assert set(labels.values()) == {"1", "3", "4"}
    assert all(labels[s] == "1" for s in li.j.roster(config()))
    li.h.save(CATEGORIES, labels)


def coin_input():
    if (ROOT / "summary.json").is_file():
        labels = w.feed.archived(ROOT, CATEGORIES.name)
    else:
        labels = json.loads(gzip.decompress(CATEGORIES.read_bytes()))
    source = li.read_input()
    assert labels.keys() == source["names"].keys()
    totals = {
        week: {k: v for k, v in amounts.items() if labels[k] == "1"}
        for week, amounts in source["totals"].items()
    }
    historical = t.ranking()["totals"]
    assert {s for week in totals for s in historical[week]} == {
        "TON-USDT-SWAP",
        "IP-USDT-SWAP",
        "ICX-USDT-SWAP",
    }
    return {
        "totals": totals,
        "names": {k: v for k, v in source["names"].items() if labels[k] == "1"},
    }


def evidence(cfg, source):
    earlier = li.evidence(li.config(), source)
    result = r.scoped(li.evidence, read_input=coin_input)(cfg, source)
    for first, second in zip(earlier, result):
        assert first["event"] == second["event"]
        assert (
            first["rank_lower_bound"] >= second["rank_lower_bound"] >= second["rank60"]
        )
        assert first["retained"] <= second["retained"]
    return result


def settle(payload):
    r.scoped(
        li.settle,
        ROOT=ROOT,
        config=config,
        evidence=evidence,
        save_rows=r.scoped(li.save_rows, ROOT=ROOT),
        __file__=__file__,
    )(payload)


def pay(cache):
    r.scoped(li.pay, MODULE=MODULE)(cache)


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pay(
            w.feed.fetch_slices(
                {"primary": li.e.a.existing()["primary"]}, w.d.audit.base.History()
            )
        )

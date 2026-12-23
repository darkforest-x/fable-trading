"""Drop a single name after turnover qualification and before risk admission."""

from __future__ import annotations

import gzip
import json
import sys
from types import SimpleNamespace

from . import m1d_leave_one_out as removal
from . import m1d_turnover_pair as base

ROOT = base.ROOT.parent / "exp-spike-m1d-turnover-removal-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_turnover_removal"
ARMS = ("rising", "either")
r, o, e = base.r, base.o, base.e
pay = r.scoped(removal.pay, MODULE=MODULE)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parent"] == base.ROOT.name and cfg["summary"] == o.sha(
        base.ROOT / "summary.json"
    )
    assert cfg["method"] == o.sha(removal.ROOT / "summary.json")
    prior = removal.config()
    assert cfg["symbols"] == prior["symbols"] and tuple(cfg["arms"]) == ARMS
    parent = base.config()
    for key in ("risk", "fixed", "controls", "costs", "gate", "dates_utc_exclusive"):
        assert cfg[key] == parent[key] == prior[key]
    assert len(removal.roster(cfg)) == len(set(removal.roster(cfg))) == 60
    return cfg


def settle(payload):
    q = SimpleNamespace(**dict(vars(e.q), ARMS=ARMS))
    rewind = r.scoped(e.z.reconcile, q=q)
    z = SimpleNamespace(**dict(vars(e.z), reconcile=rewind))
    engine = SimpleNamespace(**dict(vars(e), q=q, z=z))
    recover = r.scoped(removal.prepare, e=engine)
    write = r.scoped(removal.save_csv, ROOT=ROOT)
    run = r.scoped(
        removal.settle,
        ROOT=ROOT,
        config=config,
        g=base,
        prepare=recover,
        save_csv=write,
        e=engine,
        __file__=__file__,
    )
    run(payload)


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pay(base.w.feed.fetch_slices(removal.pairs(), base.w.d.audit.base.History()))

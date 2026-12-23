"""One fixed 2026-12-23 UTC native observation. No trading or service changes."""

import json

from . import m1d_annual_roster as a
from . import m1d_rank_sighting as parent

ROOT = a.ROOT.parent / "exp-spike-m1d-anchor-sighting-okx60-20261223-v1"
SIGNAL = ROOT / "first-seen.json"


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parent"] == a.ROOT.name and cfg["summary"] == a.o.sha(a.ROOT / a.RANKS)
    data = a.read(a.RANKS)
    assert set(cfg["symbols"]) == set(data["anchor"]) & set(data["names"])
    assert set(cfg["missing"]) == set(data["anchor"]) - set(data["names"])
    assert cfg["symbols"][0] == a.mk.REF and len(set(cfg["symbols"])) == len(
        cfg["symbols"]
    )
    original, _ = parent.config()
    for k in ("arms", "risk", "gate", "fixed", "costs"):
        assert cfg[k] == original[k]
    cut = parent.f.ms(cfg["observed_close_utc"])
    assert cut % a.o.QUARTER == 0 and parent.f.ms(cfg["registered"]) < cut
    return cfg, cut


def observe(exe, desk, book, week, clock, minimum):
    cfg, _ = config()
    return {
        "anchor": parent.f.observe(
            exe, desk, book, cfg["symbols"], week, clock, minimum
        )
    }


def run():
    once = a.r.scoped(parent.once, ROOT=ROOT, SIGNAL=SIGNAL, observe=observe)
    a.r.scoped(parent.run, ROOT=ROOT, config=config, once=once, __file__=__file__)()


if __name__ == "__main__":
    run()

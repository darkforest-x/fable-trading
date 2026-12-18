"""Check the archived OKX26 event paths and optionally verify full Mac chart prefixes.

Set SPIKE_DEBUG_PRODUCTS to the matching macOS Debug products directory for native checks.
"""
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess

import numpy as np
import pytest

from yoyo.research_workspace.playbook_recovery import replay

DATA = (Path(__file__).resolve().parents[2] / "experiments/active" /
        "exp-playbook-v4-v3-recovery-okx26-20261218-v1/okx26-events.json")


def test_fixed_recovery_denominators():
    records = json.loads(DATA.read_text())
    replay.verify_review(records["events"])
    new = [r for r in records["events"] if r["sample"] != "review" and "t4" in r]
    later = [r for r in new if r["state"] == "later"]
    assert len({(r["symbol"], r["pivot"]) for r in new}) == len(new) == 336
    assert len(later) == 16 and all(r["msb3"] == r["msb4"] for r in later)
    assert sum(r["wait_first"] == "mid" for r in later) == 4
    clean = [r for r in later if r.get("remaining")]
    assert len(clean) == 11
    for held, n, hits, expected in [(True, 5, 4, .82275), (False, 6, 1, .46624)]:
        group = [r["remaining"] for r in clean if (r["lost_closes"] == 0) == held]
        assert len(group) == n and all(r["controls"] for r in group)
        assert sum(r["first"] == "mid" for r in group) == hits
        assert np.isclose(np.mean([r["random_mid"] for r in group]), expected, atol=1e-5)


def _prefix(args):
    sym, subset, directory = args
    spec = directory / f"{sym}.json"
    spec.write_text(json.dumps([{k: r[k] for k in ("t3", "t4", "origin", "extreme") if k in r}
                                for r in subset]))
    m, q, h, _, _ = replay.load(sym)

    def extra(symbol, period, step):
        uri = (replay.STORE / f"{symbol}-USDT-SWAP.sqlite3").as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True) as db:
            return replay.bars(db, period, step, int(m[0, 0])).tobytes()

    payload = q.tobytes() + h.tobytes() + extra("BTC", "1H", 3600) + extra(sym, "4H", 14400)
    return subprocess.check_output([directory / "verify", sym, spec], input=payload).decode().splitlines()


@pytest.mark.skipif(not os.getenv("SPIKE_DEBUG_PRODUCTS"), reason="Requires local SPIKE and OKX history")
def test_observable_at_trigger_and_prior_close(tmp_path):
    data = json.loads(DATA.read_text())
    debug = Path(os.environ["SPIKE_DEBUG_PRODUCTS"])
    mac = debug / "SPIKE.app/Contents/MacOS"
    lib = mac / "SPIKE.debug.dylib"
    assert hashlib.sha256(lib.read_bytes()).hexdigest() == data["native_sha256"]
    source = Path(__file__).with_name("playbook_recovery_prefix.swift")
    subprocess.run(["xcrun", "swiftc", "-O", "-I", debug, "-Xlinker", "-rpath", "-Xlinker",
                    mac, lib, source, "-o", tmp_path / "verify"], check=True)
    active = {(r["symbol"], r["t4"]): r for r in data["events"] if "t4" in r}
    jobs = [(s, [r for (sym, _), r in active.items() if sym == s], tmp_path) for s in replay.UNIVERSE]
    watching = []
    with ProcessPoolExecutor(4) as pool:
        for lines in pool.map(_prefix, jobs):
            for line in lines:
                s, t, stage, kind, msb, confirmed = line.split()
                r = active.pop((s, int(t)))
                if float(confirmed) > 0 and float(confirmed) != r.get("t3"):
                    # An MSB printed exactly at week expiry can already be invalidated.
                    assert stage == "invalidated" and float(confirmed) == r["week_end"]
                if stage == "watching" and r["sample"] != "review":
                    assert float(msb) == r["msb4"] and kind in ("M1-A", "M1-C")
                    watching.append(r)
    assert not active
    inside = [r for r in watching if r["from4"]["price"] < r["v3_bound"] < r["mid"]]
    assert len(watching) == 33 and sum(r["state"] == "later" for r in watching) == 14
    assert len(inside) == 12 and sum(r["state"] == "later" for r in inside) == 11
    assert sum(r["from4"]["first"] == "mid" for r in inside) == 5

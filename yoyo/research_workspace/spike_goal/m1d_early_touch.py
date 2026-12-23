"""Separate an early upper-edge visit from the close of its second M5 bar.

All intervals are viewed history. Use exactly the same native position ledgers.
"""

from __future__ import annotations

import gzip
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import m1d_held_2022 as u

q, w, m, h, r, o, c, a, z = u.q, u.w, u.m, u.h, u.r, u.o, u.c, u.a, u.z
ROOT = u.ROOT.parent / "exp-spike-m1d-early-touch-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_early_touch"
ARMS = (*q.ARMS, "early20")


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parent"] == u.ROOT.name and cfg["summary"] == o.sha(
        u.ROOT / "summary.json"
    )
    old = u.config()
    for key in ("risk", "costs", "controls", "fixed", "gate"):
        assert cfg[key] == old[key]
    assert (
        cfg["dates_utc_exclusive"]
        == old["dates_utc_exclusive"][:2] + z.config()["dates_utc_exclusive"]
    )
    assert cfg["primary"] == ARMS[-1] and tuple(cfg["arms"]) == ARMS
    return cfg


def early(h1, h2, cl3, edge, rank):
    """Only M5 highs 1-2, final close of the first M15, H1 edge and prior-week rank."""
    return ((h1 >= edge) | (h2 >= edge)) & (cl3 < edge) & (rank > 0) & (rank <= 20)


def masks(paths, events, saved):
    script = """
import json,sys,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_early_touch import early
x=np.asarray(json.load(sys.stdin),dtype=float)
mask=vbt.IndicatorFactory(input_names=['h1','h2','cl3','edge','rank'],output_names=['ok'])
passed=mask.from_apply_func(early).run(*x.T).ok.to_numpy().reshape(-1).tolist()
print(json.dumps([vbt.__version__,passed]))
"""
    assert paths.keys() == events.keys() == saved.keys()
    values = [[v[0], v[1], v[5], v[6], events[k]["rank"]] for k, v in paths.items()]
    ver, ok = json.loads(
        subprocess.check_output(
            [str(Path.home() / ".local/bin/vectorbt-python"), "-c", script],
            input=json.dumps(values).encode(),
        )
    )
    assert ok == [early(*v) for v in values]
    tags = {}
    for (k, v), passed in zip(paths.items(), ok):
        labels = [t for t in q.ARMS if t in saved[k]]
        assert ("prior20" in labels) == (
            max(v[:3]) >= v[6] > v[5] and 1 <= events[k]["rank"] <= 20
        )
        assert ("held20" in labels) == (passed and v[4] < v[6])
        tags[k] = labels + (["early20"] if passed else [])
    return ver, tags, paths


def rolling_years(values):
    months = list(values)
    windows = {
        months[i]: sum(values[k] for k in months[i : i + 12])
        for i in range(len(months) - 11)
    }
    return {
        "count": len(windows),
        "positive": sum(v > 0 for v in windows.values()),
        "net": windows,
    }


def settle(payload):
    import nautilus_trader
    import pandas as pd

    cfg = config()
    parent = json.loads((u.ROOT / "summary.json").read_text())
    assert parent["versions"] == [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    cache = {
        (s, lft, end): (src, np.asarray(bars)) for s, lft, end, src, bars in payload
    }
    docs = [
        w.feed.archived(loc, "okx60-accounts.json.gz")
        for loc in (u.POOLED, q.ROOT, a.ROOT)
    ]
    proof = w.checks(cache)
    assert {(s, lft, end): digest for s, lft, end, _, digest in proof} == {
        (s, lft, end): digest
        for doc in docs
        for s, lft, end, _, digest in doc["windows"]
    }
    frames, receipts, saved, meta, labels, paths = {}, {}, {}, {}, {}, {}
    cuts = list(map(o.millis, cfg["dates_utc_exclusive"]))
    for i, (doc, pairs) in enumerate(
        zip(docs, (u.earlier(), q.earlier(), a.existing()))
    ):
        original = doc["record"]
        assert paths.keys().isdisjoint(doc["subbars"])
        paths.update(doc["subbars"])
        labels.update(original["gates"])
        meta.update(
            doc["events"]
            if i < 2
            else w.feed.archived(w.ROOT, "okx60-accounts.json.gz")["events"]
        )
        market = q.market if i < 2 else m.rule.market
        for name, pair in pairs.items():
            n = "early_" + name if not i else name
            assert n not in frames and all(
                v[0]["window"] == cuts[len(frames) : len(frames) + 2] for v in pair
            )
            group, marks, grid, _ = w.combine(
                *(z.frame(item, cache, market) for item in pair)
            )
            facts = m.features(group, cache, True)
            assert all(v == original["facts"][k] for k, v in facts.items())
            frames[n] = group, marks, grid, facts
            receipts[n] = {
                "book": {
                    "alternative": [t for item in pair for t in item[0]["alternative"]]
                }
            }
            saved[n] = original["accounts"][name]
    assert a.extract(frames, lambda n, t: cache[m.rule.window(t)][1]) == paths
    gating = masks(paths, meta, labels)
    assert gating[0] == parent["vectorbt"]
    total, record, groups, curves = r.scoped(w.evaluate, LABELS=ARMS)(frames, gating)
    assert len(groups) == 9
    for tag in ARMS:
        del total[tag]["pass"]
        if tag in q.ARMS:
            assert all(record["accounts"][n][tag] == saved[n][tag] for n in groups)
            assert (
                json.loads(gzip.decompress(c.pack(total[tag])))
                == parent["history_54_months"]["total"][tag]
            )
    periods, years = {}, {}
    calc = r.scoped(h.summarize, ARMS=ARMS)
    for i, n in enumerate(groups):
        half = calc((n,), groups, record["accounts"], curves)
        for values in half.values():
            values["pass"] = w.half_pass(values)
        periods[n] = half
        if i % 2 == 1:
            years[cfg["dates_utc_exclusive"][i - 1]] = calc(
                tuple(groups)[i - 1 : i + 1], groups, record["accounts"], curves
            )
    checks = {
        t: all(part[t]["pass"] for part in [*years.values(), *periods.values()])
        for t in ARMS
    }
    rolling = {
        t: {g: rolling_years(total[t][g]["monthly"]) for g in h.GROUPS} for t in ARMS
    }
    family = {
        s: "OKX34" if s in a.config()["symbols"] else "OKX26"
        for s in w.feed.config()["symbols"]
    }
    r.scoped(w.export, ROOT=ROOT)(record, groups, total, ARMS[-1], meta, family)
    h.save(
        ROOT / "okx60-accounts.json.gz",
        {"record": record, "windows": proof, "events": meta, "subbars": paths},
    )
    out = {
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "checks": {
            "marks": len(proof),
            "parent_accounts": len(groups) * len(q.ARMS) * len(h.GROUPS),
            "room": len(paths),
        },
        "total": total,
        "periods": periods,
        "years": years,
        "rolling_years": rolling,
        "exit_audit": w.x.details(total, frames, receipts, record),
        "passes": checks,
        "versions": parent["versions"],
        "vectorbt": gating[0],
        "parent": cfg["summary"],
        "training_eligible": False,
        "production_eligible": False,
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx60-*"))]
        },
        "sources": {**parent["sources"], Path(__file__).name: o.sha(Path(__file__))},
    }
    dst = ROOT / "summary.json"
    out = json.loads(gzip.decompress(c.pack(out)))
    if dst.exists():
        saved = json.loads(dst.read_text())
        assert all(
            saved[k] == v for k, v in out.items() if k not in ("code", "created_utc")
        )
    else:
        dst.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def pay(cache):
    r.scoped(z.pay, MODULE=MODULE)(cache)


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pairs = {"early_" + k: v for k, v in u.earlier().items()}
        pairs.update(q.earlier())
        pairs.update(a.existing())
        pay(w.feed.fetch_slices(pairs, w.d.audit.base.History()))

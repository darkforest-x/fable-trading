"""Join previously settled, flat-ended M1-D ledgers without reselecting any event.

Use the archived 5-minute exposures only to restore the missing intra-period
equity curves. Require every admission, payment, exit, skip and draw to agree.
"""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import m1d_held_liquidity as q

a, w, h, m, o, c, r = q.a, q.w, q.h, q.m, q.o, q.c, q.r
ROOT = q.ROOT.parent / "exp-spike-m1d-held-path-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_held_path"
NAMES = (*h.KEYS, *w.NAMES)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    for src in (q.ROOT, a.ROOT):
        assert cfg["parents"][src.name] == o.sha(src / "summary.json")
        parent = json.loads((src / "config.json").read_text())
        for k in ("risk", "costs", "fixed", "controls"):
            assert cfg[k] == parent[k]
    assert tuple(cfg["arms"]) == q.ARMS
    return cfg


def frame(item, cache, market):
    book, (rows, tickets), rates, _ = item
    chosen = {v["event"] for v in rows if r.accepts(v)}
    kept = [t for t in tickets if t["event"] in chosen]
    assert chosen == {t["event"] for t in kept if not t["draw"]}
    prices, grid = market(book, kept, rates, cache)
    return (rows, kept), prices, grid, {}


def reconcile(name, part, record):
    """Only reconstruct the marks on an existing ledger, no order rematching."""
    (_, tickets), prices, grid, _ = part
    curves = {}
    for arm in q.ARMS:
        curves[arm] = {}
        selected = [t for t in tickets if arm in record["gates"][t["event"]]]
        for label, orders in m.rule.parent.chain.cc.groups(selected):
            original = record["accounts"][name][arm][label]
            ledger = c.allocate(orders, prices, grid, sample_at=slice(None))
            eq = ledger.pop("sampled_equity")
            assert ledger == original and eq[288] == c.CAPITAL
            assert all(t["last"] < len(grid) for t in orders)
            curves[arm][label] = (grid, eq)
    return curves


def check_totals(arms, sources):
    for tag in q.ARMS:
        for group in h.GROUPS:
            joined = arms[tag][group]
            left, right = [v["total"][tag][group] for v in sources]
            assert all(joined[k] == left[k] + right[k] for k in ("trades", "win"))
            factor = left["end"] / c.CAPITAL
            assert abs(joined["end"] - factor * right["end"]) < 1e-7
            assert joined["max_dd"] + 1e-10 >= max(left["max_dd"], right["max_dd"])
            for key, v in left["components"].items():
                assert (
                    abs(
                        joined["components"][key]
                        - v
                        - factor * right["components"][key]
                    )
                    < 1e-7
                )
            assert len(joined["monthly"]) == 42 and joined["six_month_windows"] == 37


def settle(payload):
    import platform

    import nautilus_trader
    import pandas as pd

    cfg = config()
    srcs = q.ROOT, a.ROOT
    sources = [json.loads((p / "summary.json").read_text()) for p in srcs]
    assert all(
        s["versions"]
        == [
            platform.python_version(),
            np.__version__,
            pd.__version__,
            nautilus_trader.__version__,
        ]
        for s in sources
    )
    parts = [w.feed.archived(src, "okx60-accounts.json.gz") for src in srcs]
    cache = {(s, i, j): (src, np.asarray(data)) for s, i, j, src, data in payload}
    hashes = {(s, l, u): sha for v in parts for s, l, u, _, sha in v["windows"]}
    assert hashes == {(s, l, u): sha for s, l, u, _, sha in w.checks(cache)}
    both = {**q.earlier(), **a.existing()}
    dates = list(map(o.millis, cfg["dates_utc_exclusive"]))
    assert tuple(both) == NAMES and len(dates) == len(NAMES) + 1
    groups, curves, frames, alt = {}, {}, {}, {}
    merged = {}
    for k in ("accounts", "gates"):
        left, right = [p["record"][k] for p in parts]
        assert left.keys().isdisjoint(right)
        merged[k] = {**left, **right}
    for i, (name, pair) in enumerate(both.items()):
        assert all(item[0]["window"] == dates[i : i + 2] for item in pair)
        market = q.market if name in h.KEYS else m.rule.market
        frames[name] = w.combine(*(frame(v, cache, market) for v in pair))
        groups[name] = frames[name][0]
        alt[name] = {
            "book": {
                "alternative": [
                    ticket for item in pair for ticket in item[0]["alternative"]
                ]
            }
        }
        curves[name] = reconcile(name, frames[name], merged)
    total = r.scoped(h.summarize, ARMS=q.ARMS)(
        NAMES, groups, merged["accounts"], curves
    )
    for v in total.values():
        del v["pass"]
    check_totals(total, sources)
    meta = {
        **parts[0]["events"],
        **w.feed.archived(w.ROOT, "okx60-accounts.json.gz")["events"],
    }
    family = {
        s: "OKX34" if s in a.config()["symbols"] else "OKX26"
        for s in w.feed.config()["symbols"]
    }
    for tag in q.ARMS:
        r.scoped(w.export, ROOT=ROOT)(merged, groups, total, tag, meta, family)
    marks = {}
    for tag in q.ARMS:
        marks[tag] = {}
        for label in h.GROUPS:
            factor = 1.0
            daily = []
            for n in NAMES:
                grid, path = curves[n][tag][label]
                daily.extend(
                    [
                        [int(t), float(v * factor)]
                        for t, v in zip(grid[576::288], path[576::288])
                    ]
                )
                factor *= path[-1] / c.CAPITAL
            assert daily[0][0] == dates[0] + w.DAY and daily[-1][0] == dates[-1]
            assert np.all(np.diff([pair[0] for pair in daily]) == w.DAY)
            marks[tag][label] = daily
    h.save(ROOT / "okx60-daily.json.gz", marks)
    out = {
        "total": total,
        "checks": {
            "accounts": len(both) * len(q.ARMS) * len(h.GROUPS),
            "windows": len(cache),
        },
        "exit_audit": w.x.details(total, frames, alt, merged),
        "parents": cfg["parents"],
        "versions": sources[0]["versions"],
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path,
                [
                    __file__,
                    q.__file__,
                    a.__file__,
                    w.__file__,
                    m.rule.__file__,
                    c.__file__,
                    h.__file__,
                ],
            )
        },
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx60-*"))]
        },
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "training_eligible": False,
        "production_eligible": False,
    }
    doc = ROOT / "summary.json"
    out = json.loads(gzip.decompress(c.pack(out)))
    if doc.exists():
        saved = json.loads(doc.read_text())
        assert all(
            saved[k] == v for k, v in out.items() if k not in ("code", "created_utc")
        )
    else:
        doc.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def pay(cache):
    payload = [
        [s, int(i), int(j), src, v.tolist()]
        for (s, i, j), (src, v) in sorted(cache.items())
    ]
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "settle"],
        input=c.pack(payload),
        check=True,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pay(
            w.feed.fetch_slices(
                {**q.earlier(), **a.existing()}, w.d.audit.base.History()
            )
        )

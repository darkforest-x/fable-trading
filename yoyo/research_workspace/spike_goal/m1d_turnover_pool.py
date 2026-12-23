"""OOS-by-name stress of a fixed liquidity screen on one shared capital book.

All orders and controls were already paid. Preserve the original ranks when
adding turnover-only names, then measure a full common ranking separately.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np

from . import m1d_profit_first as pf
from . import m1d_turnover_transfer as tr

a, h, e, r, w, o = tr.a, tr.h, tr.e, tr.r, tr.w, tr.o
ROOT = pf.ROOT.parent / "exp-spike-m1d-turnover-pool-okx82-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_turnover_pool"
ARMS = ("original", "add_rising", "rank82", "rising60", "rising22", "rising82")
pay = r.scoped(pf.rv.s.pay, MODULE=MODULE)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    for mod in (pf, tr, a):
        assert cfg["parents"][mod.ROOT.name] == o.sha(mod.ROOT / "summary.json")
        old = mod.config()
        for key in ("risk", "controls", "fixed", "costs", "gate"):
            assert cfg[key] == old[key]
        assert cfg["dates_utc_exclusive"] == old["dates_utc_exclusive"][-3:]
    assert (
        json.loads((pf.ROOT / "okx60-selection.json").read_text())["selected"]
        == "either"
    )
    assert tuple(cfg["arms"]) == ARMS and cfg["symbols"] == tr.config()["symbols"]
    return cfg


def groups():
    original = e.a.existing()
    source = tr.read(tr.INPUTS)
    packets = tr.read(tr.SCAN)["packets"]
    out = {}
    for n in a.HALVES:
        book = tr.read(f"okx22-{n}-orders.json.gz")["book"]
        rows = tr.mk.executable({n: packets[n]})[n][2]
        assert {t["event"] for t in book["tickets"] if not t["draw"]} == {
            v["event"] for v in rows
        }
        out[n] = (
            *original[n],
            (book, (rows, book["tickets"]), source[n]["period"]["funding"], {}),
        )
    return out


def slices(old, annual):
    """Cut the two original SHA-pinned price inputs to the required trade intervals."""
    cache = {}
    for n, parts in groups().items():
        fresh = {s: np.asarray(px) for s, px in annual[n].items()}
        for s, px in fresh.items():
            assert (
                hashlib.sha256(px.astype("<f8").tobytes()).hexdigest()
                == parts[2][0]["instruments"][s]["ohlc_sha256"]
            )
        for i, (_, (rows, orders), *_) in enumerate(parts):
            keep = {v["event"] for v in rows if r.accepts(v)}
            for t in orders:
                if t["event"] not in keep:
                    continue
                key = e.m.rule.window(t)
                s, left, end = key
                if i < 2:
                    cache[key] = old[key]
                else:
                    px = fresh[s]
                    lo, hi = px[:, 0].searchsorted([left, end])
                    cache[key] = ("okx5", px[lo:hi])
                    assert np.array_equal(
                        cache[key][1][:, 0], np.arange(left, end, o.FIVE)
                    )
    return cache


def eligibility(original, up, top):
    """At t, up is the prior weekly turnover increase. Top uses only the preceding week."""
    return [
        k
        for k, ok in zip(
            ARMS, (original, original or up, top or up, up == 1, up == 2, bool(up))
        )
        if ok
    ]


def build(cache, cfg):
    older = w.feed.archived(pf.ROOT, "okx60-accounts.json.gz")
    extra = tr.read("okx22-accounts.json.gz")
    old = set(a.b.j.roster(a.config()))
    more = set(cfg["symbols"])
    assert len(old | more) == 82 and not old & more
    ranks = a.read(a.RANKS)["weekly"]
    common = {k: a.restricted(row, old | more) for k, row in ranks.items()}
    events = {}
    receipts = {}
    frames = {}
    for n, parts in groups().items():
        f = [e.z.frame(item, cache, e.m.rule.market) for item in parts]
        group, px, grid, _ = w.combine(w.combine(f[0], f[1]), f[2])
        facts = e.m.features(group, cache, True)
        frames[n] = group, px, grid, facts
        receipts[n] = {
            "book": {
                "alternative": [v for item in parts for v in item[0]["alternative"]]
            }
        }
        for row in group[0]:
            k = row["event"]
            assert k not in events
            events[k] = row
            if k in facts:
                source = older if row["symbol"] in old else extra
                assert facts[k] == source["record"]["facts"][k]
    facts = {k: v for f in frames.values() for k, v in f[3].items()}
    version, tops, meta = w.gates(facts, common, events)
    assert version == older["record"]["version"] == extra["record"]["version"]
    tags = {}
    for k, info in meta.items():
        first = info["symbol"] in old
        ref = older if first else extra
        t = ref["record"]["gates"][k]
        assert ("unranked" in t) == ("all60" in tops[k])
        source = (older["events"] if first else extra["features"])[k]
        assert source["amount"] == info["amount"]
        up = (1 if first else 2) if "rising" in t else 0
        tags[k] = eligibility(first and "either" in t, up, "prior20" in tops[k])
        info.update(
            source="old60" if first else "extra22",
            rank60=source.get("rank"),
            rising=bool(up),
        )
    return frames, receipts, events, (version, tags, {}), meta, older, extra


def export(tag, groups, record, amounts, meta):
    def keep(row):
        return tag in record["gates"].get(row["event"], [])

    sub = {n: {"far_room": v[tag]} for n, v in record["accounts"].items()}
    with TemporaryDirectory() as folder:
        raw = Path(folder) / "ledger.csv"
        r.scoped(h.export, replay=SimpleNamespace(accepts=keep))(
            raw, a.HALVES, groups, sub, amounts[tag]["all"]
        )
        with raw.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
    rows[0].extend(["roster", "rising", "prior_rank60", "prior_rank82"])
    for row in rows[1:]:
        info = meta[row[30]]
        row.extend([info["source"], int(info["rising"]), info["rank60"], info["rank"]])
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    value = buf.getvalue().encode("utf-8-sig")
    path = ROOT / f"okx82-{tag}.csv"
    if path.exists():
        assert path.read_bytes() == value
    else:
        path.write_bytes(value)


def settle(payload):
    import nautilus_trader
    import pandas as pd

    cfg = config()
    versions = [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    assert all(
        versions == json.loads((m.ROOT / "summary.json").read_text())["versions"]
        for m in (pf, tr)
    )
    cache = {(s, i, j): (src, np.asarray(data)) for s, i, j, src, data in payload}
    frames, receipts, events, gating, meta, original, extra = build(cache, cfg)
    total, record, books, curves = r.scoped(w.evaluate, LABELS=ARMS)(frames, gating)
    for n, rec in record["accounts"].items():
        for tag, ref, k in (
            ("original", original, "either"),
            ("rising60", original, "rising"),
            ("rising22", extra, "rising"),
        ):
            assert rec[tag] == ref["record"]["accounts"][n][k], (n, tag)
    stats = {}
    for label, keys in [("annual", a.HALVES), *((n, (n,)) for n in a.HALVES)]:
        current = (
            total
            if label == "annual"
            else r.scoped(h.summarize, ARMS=ARMS)(
                keys, books, record["accounts"], curves
            )
        )
        stats[label] = {
            tag: pf.stats(
                [record["accounts"][n][tag] for n in keys], current[tag], events
            )
            for tag in ARMS
        }
    for tag in ARMS:
        export(tag, books, record, total, meta)
    h.save(
        ROOT / "okx82-accounts.json.gz",
        {
            "record": record,
            "metadata": meta,
            "slices": [[s, i, j, d] for s, i, j, _, d in w.checks(cache)],
        },
    )
    report = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "versions": versions,
        "vectorbt": gating[0],
        "total": total,
        "stats": stats,
        "exit_audit": w.x.details(total, frames, receipts, record),
        "marks": len(cache),
        "training_eligible": False,
        "production_eligible": False,
        "sources": {
            v.name: o.sha(v)
            for v in map(
                Path,
                (
                    __file__,
                    tr.__file__,
                    pf.__file__,
                    e.z.__file__,
                    w.__file__,
                    e.m.rule.__file__,
                ),
            )
        },
        "files": {
            v.name: o.sha(v)
            for v in [ROOT / "config.json", *sorted(ROOT.glob("okx82-*"))]
        },
    }
    report = json.loads(gzip.decompress(e.c.pack(report)))
    path = ROOT / "summary.json"
    if path.exists():
        old = json.loads(path.read_text())
        assert all(
            old[k] == v for k, v in report.items() if k not in ("code", "created_utc")
        )
    else:
        path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pay(w.feed.fetch_slices(groups(), w.d.audit.base.History()))

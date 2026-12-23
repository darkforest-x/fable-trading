"""Replay the single recovered OKX ranking slot, holding all clocks fixed.

The three M5 sub-bars end at the M15 decision. They exclude the delayed
execution quote. A changed signal set requires a separate capital settlement.
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import zipfile
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import m1d_coverage_check as g

a, b, w, t, o = g.a, g.b, g.w, g.t, g.o
h, mk, r = a.h, a.mk, a.r
ROOT = g.ROOT.parent / "exp-spike-m1d-soph-week-okx288-20261223-v1"
FILE = "okx288-one-week.json.gz"
MONTHS = ("2026-07", "2026-08", "2026-09")


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parent"] == g.ROOT.name and cfg["summary"] == o.sha(
        g.ROOT / "summary.json"
    )
    for k in (
        "fixed",
        "risk",
        "costs",
        "arms",
        "controls",
        "gate",
        "earlier",
        "source",
    ):
        assert cfg[k] == g.config()[k]
    info = json.loads((g.ROOT / "summary.json").read_text())
    assert info["stats"]["changes"]["weekly"] == {
        cfg["week"]: {"in": [cfg["symbol"]], "out": [cfg["out"]]}
    }
    return cfg


def setup(cfg, proof):
    s, week = cfg["symbol"], cfg["week"]
    _, old, _ = g.coverage(g.config())
    weekly = {k: {} for k in a.read(a.RANKS)["weekly"]}
    weekly[week] = {s: proof["weeks"][week][s]}
    names = {s: int(old[s]["list_time"]), mk.REF: b.read(b.RANKS)["names"][mk.REF]}
    q = mk.jobs({"weekly": weekly, "new": [s], "names": names})
    assert q["active_weeks"] == {s: [week]} and len(q["schedule"]) == 2
    return q


def exact_benchmark(market, source):
    book, checks = mk.pack_charts(market)
    archived = [v for v in source["checks"] if v[0] == mk.REF]
    assert len(checks) == len(archived) == 3
    assert all(v[:4] == p[:4] and v[-1] == p[-1] for v, p in zip(checks, archived))
    return book, checks


def series(s, provenance, files):
    arrays = []
    for month in MONTHS:
        body = files[month]
        assert hashlib.sha256(body).hexdigest() == provenance[s + "/" + month]["sha256"]
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            raw = z.read(f"{s}-candlesticks-{month}.csv")
            assert all(
                row.startswith(s.encode() + b",") and row.endswith(b",1")
                for row in raw.splitlines()[1:]
            )
            x = np.loadtxt(
                io.BytesIO(raw), delimiter=",", skiprows=1, usecols=[8, 1, 2, 3, 4, 5]
            )
        mk.DATA.check(x, *mk.boundary(month), 60000)
        arrays.append(x)
    x = np.vstack(arrays)
    start, end = mk.boundary(MONTHS[0])[0], mk.boundary(MONTHS[-1])[1]
    mk.DATA.check(x, start, end, 60000)
    result = {}
    for k, step in mk.DATA.STEPS.items():
        data = w.d.traded_bars(x, step // 60000)
        mk.DATA.check(data, start, end, step)
        result[s, k] = data, "verified OKX retired minutes"
    return result


def gate(row, x):
    t0 = row["t"]
    i = x[:, 0].searchsorted(t0)
    window = x[i - 3 : i]
    assert np.array_equal(window[:, 0], np.arange(t0 - o.QUARTER, t0, o.FIVE))
    assert row["entry_time"] == t0 + o.FIVE and row["close"] == window[2, 4]
    upper = row["high"]
    standard = r.accepts(row) and max(window[:, 2]) >= upper > row["close"]
    strict = standard and a.e.a.held(
        window[0, 2], window[1, 2], window[1, 4], window[2, 4], upper
    )
    return {
        "event": row["event"],
        "weekly": bool(standard),
        "held_weekly": bool(strict),
    }


def replay(market, files):
    cfg = config()
    s, week = cfg["symbol"], cfg["week"]
    old = b.read("okx288-scan.json.gz")
    proof = w.feed.archived(g.ROOT, g.WEEKS)
    q = setup(cfg, proof)
    book, checks = exact_benchmark(market, old)
    book.update(series(s, proof["sources"], files))
    build, desk, paper = o.load_adapter()
    assert paper.MIN_STOP_FRACTION == q["minimum_stop"]
    q = deepcopy(q)
    q["symbols"] = [mk.REF, s]
    h.stamp(r.memory(desk, book), q)
    if (ROOT / FILE).exists():
        packets = w.feed.archived(ROOT, FILE)["packets"]
    else:
        packets = h.scan({"one": q}, {"one": book}, build, desk)
        w.x.strip_benchmark(packets, [s])
    for job, batch in zip(q["schedule"], packets["one"]["batches"]):
        assert (
            job["feed_sha"] == batch["feed_sha"]
            and job["clip_sha"] == batch["clip_sha"]
        )
    _, excluded, rows = mk.executable(packets)["one"]
    new = [gate(row, book[s, "5m"][0]) for row in rows]
    record = a.read("okx288-accounts.json.gz")
    original = record["events"]["weekly"]
    paid = record["record"]
    out = cfg["out"]
    assert old["inputs"]["active_weeks"][out] == [week]
    removed = {
        k: paid["gates"][k]
        for k, v in original.items()
        if v["symbol"] == out and v["week"] == week
    }
    changes = {}
    for arm in ("weekly", "held_weekly"):
        selected = {k for k, labels in paid["gates"].items() if arm in labels}
        booked = {
            v["event"]
            for n in a.HALVES
            for v in paid["accounts"][n][arm]["independent"]
        }
        assert selected == booked
        changes[arm] = {
            "out": sorted(selected & removed.keys()),
            "in": [v["event"] for v in new if v[arm]],
        }
    scans = a.scan_counts(packets)["one"]
    h.save(
        ROOT / FILE,
        {
            "packets": packets,
            "inputs": q,
            "excluded": excluded,
            "benchmark": checks,
            "review": new,
            "removed": removed,
        },
    )
    result = {
        "parent": cfg["summary"],
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scan": scans,
        "changes": changes,
        "settlement_required": any(
            ids for ans in changes.values() for ids in ans.values()
        ),
        "production_eligible": False,
        "training_eligible": False,
        "source": o.sha(Path(__file__)),
        "files": {k: o.sha(ROOT / k) for k in ("config.json", FILE)},
    }
    path = ROOT / "summary.json"
    if path.exists():
        stored = json.loads(path.read_text())
        assert all(
            stored[k] == v
            for k, v in result.items()
            if k not in ("code", "created_utc")
        )
    else:
        path.write_text(json.dumps(result, indent=2) + "\n")
    return result


def run():
    cfg = config()
    source = b.read("okx288-scan.json.gz")
    market = mk.Market(source["inputs"])
    market.windows = {k: v for k, v in market.windows.items() if k[0] == mk.REF}
    market.run("warm")
    market.run("months")
    assert mk.checked(market, mk.scan_windows(market)) == (1, 1)
    urls = w.feed.archived(g.ROOT, g.WEEKS)["sources"]
    files = {
        mo: w.d.data.fetch(market.static, urls[cfg["symbol"] + "/" + mo]["url"])
        for mo in MONTHS
    }
    replay(market, files)


if __name__ == "__main__":
    run()

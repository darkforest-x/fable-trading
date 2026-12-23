"""Audit missing competitors without changing the archived annual roster or returns.

Use exact OKX minute quote amounts for the seven full UTC days before each
Monday. The provider snapshot locates candidates, never their trading dates.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from pathlib import Path

from . import m1d_annual_roster as a

t, b, o, w = a.t, a.b, a.o, a.w
ROOT = a.ROOT.parent / "exp-spike-m1d-coverage-check-okx288-20261223-v1"
WEEKS = "okx288-quote-audit.json.gz"


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parent"] == a.ROOT.name and cfg["summary"] == o.sha(
        a.ROOT / "summary.json"
    )
    assert cfg["source"] == t.config()["source"] == w.d.data.MONTH
    assert cfg["freeze_utc"] == a.config()["freeze_utc"]
    return cfg


def coverage(cfg):
    inventory = t.inventory(t.config())
    data = json.loads(Path(cfg["provider"]).read_text())["datasets"]["symbols"]
    current = w.feed.archived(b.li.ROOT, "okx60-listed-weekly.json.gz")["names"]
    candidates = {
        v["id"]: v
        for v in data
        if v["type"] == "perpetual"
        and v["id"].endswith("-USDT-SWAP")
        and v["availableSince"] < "2026-12-01"
        and (v.get("availableTo") or "9999") > "2025-11-17T00:00:00.000Z"
    }
    assert set(inventory) & set(current) == {"JCT-USDT-SWAP"}
    gaps = sorted(candidates.keys() - inventory.keys() - current.keys())
    partial = []
    for s in sorted(candidates.keys() & inventory.keys()):
        f = candidates[s]
        lo = max("2025-11", f["availableSince"][:7])
        hi = min("2026-11", f["availableTo"][:7])
        existing = {mo for mo, _, _ in inventory[s]}
        if any(
            lo <= mo <= hi and mo not in existing
            for mo in a.mk.months(o.millis("2025-11-17"), o.millis("2026-11-30"))
        ):
            partial.append(s)
    assert sorted(gaps + partial) == cfg["names"]
    with (ROOT.parent / cfg["earlier"] / "universe.csv").open() as fp:
        old = {
            v["instId"]: v for v in csv.DictReader(fp) if v["instId"] in cfg["names"]
        }
    assert set(old) == set(cfg["names"]) and all(
        v["asset_class"] == "crypto" for v in old.values()
    )
    assert all(old[s]["current_inst_category"] == "1" for s in gaps)
    return (
        inventory,
        old,
        {
            "records": len(candidates),
            "gaps": gaps,
            "partial": partial,
            "directory_dates": {
                s: [candidates[s]["availableSince"], candidates[s].get("availableTo")]
                for s in cfg["names"]
            },
        },
    )


def collect(cfg, cache):
    inventory, old, scope = coverage(cfg)
    client = w.d.audit.base.History()
    jobs = []
    for s in cfg["names"]:
        local = {mo: (path, size) for mo, path, size in inventory.get(s, [])}
        end = (
            o.millis("2026-11-30")
            if s in scope["gaps"]
            else int(old[s]["archive_end_ms"])
        )
        for mo in a.mk.months(o.millis("2025-11-17"), end):
            jobs.append((s, mo, local.get(mo)))

    def one(job):
        s, mo, local = job
        if (s, mo) in cache:
            return
        if local:
            f, size = local
            assert f.stat().st_size == size
            data, meta = t.daily(f, s, mo)
            origin = {"path": str(f), "bytes": size}
        else:
            url = (
                f"{cfg['source']}/{mo.replace('-', '')}/{s}-candlesticks-{mo}.zip?v=999"
            )
            body = w.d.data.fetch(client, url)
            data, meta = t.daily(io.BytesIO(body), s, mo)
            origin = {"url": url, "sha256": hashlib.sha256(body).hexdigest()}
        cache[s, mo] = data, {**meta, **origin}

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(one, jobs))
    assert len(cache) == len(jobs)
    return scope


def join(cache, cfg):
    result = {}
    invalid = []
    with localcontext() as ctx:
        ctx.prec = 48
        for sym in cfg["names"]:
            parts = defaultdict(list)
            for (s, mo), (data, _) in sorted(cache.items()):
                if s != sym:
                    continue
                for day, values in data.items():
                    if not values[2]:
                        invalid.append([s, mo, t.stamp(day)])
                    parts[day].append(values)
            result[sym] = t.join(parts)
    return result, invalid


def verify_gap(bodies):
    """Locate the absent minute from both native file granularities. No imputation."""
    import zipfile

    def rows(blob):
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            (name,) = z.namelist()
            return z.read(name).splitlines()[1:]

    first, second, month = map(rows, bodies)
    start = o.millis("2026-10-01")
    daily = first + second
    assert daily == month[: len(daily)]
    stamps = [int(row.split(b",")[8]) for row in daily]
    assert len(stamps) == len(set(stamps)) == 2879
    (missing,) = set(range(start, start + w.DAY, 60000)) - set(stamps)
    return missing


def archive_proof(cache, saved=None):
    day_names = ("2026-10-01", "2026-10-02")
    base = config()["source"].replace("/monthly", "/daily")
    files = [
        f"{base}/{day.replace('-', '')}/RVN-USDT-SWAP-candlesticks-{day}.zip?v=999"
        for day in day_names
    ]
    meta = cache["RVN-USDT-SWAP", "2026-10"][1]
    bodies = saved or [
        w.d.data.fetch(w.d.audit.base.History(), url) for url in files + [meta["url"]]
    ]
    assert hashlib.sha256(bodies[2]).hexdigest() == meta["sha256"]
    return {
        "missing": verify_gap(bodies),
        "daily": {k: hashlib.sha256(v).hexdigest() for k, v in zip(files, bodies)},
    }


def order(scores):
    return sorted(scores, key=lambda s: (-Decimal(scores[s]), s))


def changes(before, after):
    assert len(before) == len(after)
    return {
        "out": sorted(set(before) - set(after)),
        "in": sorted(set(after) - set(before)),
    }


def check_members(cfg, ranks, days):
    first = cfg["freeze_utc"]
    broad = {}
    overlap = 0
    added = 0
    gaps = []
    for week, known in sorted(ranks["weekly"].items()):
        scores = {s: x[1] for s, x in known.items()}
        assert order(scores) == sorted(known, key=lambda s: known[s][0])
        cut = o.millis(week)
        for s, data in days.items():
            total = t.weekly(data, cut)
            if total is None:
                assert s not in scores
                if min(data) <= cut - 7 * w.DAY and cut - w.DAY <= max(data):
                    gaps.append([week, s])
                continue
            if s in scores:
                assert Decimal(scores[s]) == total
                overlap += 1
            else:
                added += 1
                scores[s] = str(total)
        broad[week] = {s: [i, scores[s]] for i, s in enumerate(order(scores), 1)}
    anchor = list(broad[first])[:60]
    diff = {"anchor": changes(ranks["anchor"], anchor)}
    audit = {}
    for k, row in broad.items():
        fixed = a.restricted(row, set(anchor))
        audit[k] = {s: row[s] for s in days if s in row}
        for name, x in (("fixed", fixed), ("weekly", row)):
            original = ranks[name][k]
            baseline = sorted(original, key=lambda s: original[s][0])[:20]
            top = list(x)[:20]
            assert len(top) == 20
            if set(top) != set(baseline):
                diff.setdefault(name, {})[k] = changes(baseline, top)
    counts = {s: sum(s in v for v in audit.values()) for s in days}
    assert sum(counts.values()) == overlap + added
    return audit, {
        "union": len(broad),
        "overlap": overlap,
        "added": added,
        "counts": counts,
        "internal_gaps": gaps,
        "changes": diff,
        "best": {s: min(v[s][0] for v in audit.values() if s in v) for s in days},
    }


def finish(cache, scope, files=None):
    cfg = config()
    ranks = a.read(a.RANKS)
    days, invalid = join(cache, cfg)
    assert invalid == [["RVN-USDT-SWAP", "2026-10", "2026-10-01"]]
    issue = archive_proof(cache, files)
    audit, stats = check_members(cfg, ranks, days)
    a.h.save(
        ROOT / WEEKS,
        {
            "daily": days,
            "weeks": audit,
            "sources": {
                s + "/" + mo: meta for (s, mo), (_, meta) in sorted(cache.items())
            },
        },
    )
    out = {
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "parent": cfg["summary"],
        "scope": scope,
        "stats": stats,
        "invalid": invalid,
        "gap": issue,
        "training_eligible": False,
        "production_eligible": False,
        "files": {k: o.sha(ROOT / k) for k in ("config.json", WEEKS)},
        "source": o.sha(Path(__file__)),
    }
    dest = ROOT / "summary.json"
    if dest.exists():
        stored = json.loads(dest.read_text())
        assert all(
            stored[k] == v for k, v in out.items() if k not in ("code", "created_utc")
        )
    else:
        dest.write_text(json.dumps(out, indent=2) + "\n")
    return stats


if __name__ == "__main__":
    cache = {}
    print(finish(cache, collect(config(), cache)))

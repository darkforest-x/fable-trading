"""Only the rank competitors change, on the most recent paid six months."""

from __future__ import annotations

import csv
import gzip
import io
import json
import platform
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import numpy as np

from . import m1d_retired_rank as t

j, e, w, o, h = t.j, t.e, t.w, t.o, t.h
ROOT = t.ROOT.parent / "exp-spike-m1d-listed-rank-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_listed_rank"
INPUT = ROOT / "okx60-listed-weekly.json.gz"


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parent"] == t.ROOT.name and cfg["summary"] == o.sha(
        t.ROOT / "summary.json"
    )
    previous = t.config()
    for k in ("fixed", "risk", "costs", "controls", "symbols", "gate", "arms"):
        assert previous[k] == cfg[k]
    assert cfg["dates_utc_exclusive"] == previous["dates_utc_exclusive"][-2:]
    return cfg


def events(cfg):
    original = t.records()
    keys = {
        v["event"]
        for v in original["record"]["accounts"]["primary"]["prior20"]["independent"]
    }
    left, right = map(o.millis, cfg["dates_utc_exclusive"])
    result = {k: original["events"][k] for k in sorted(keys)}
    assert len(result) == 12 and all(left <= v["t"] < right for v in result.values())
    return result


def capture():
    cfg = config()
    client = w.d.audit.base.History()
    raw = w.d.data.fetch(client, cfg["listing"], {"instType": "SWAP"})
    when = datetime.now(timezone.utc).isoformat()
    names = {
        v["instId"]: int(v["listTime"])
        for v in raw
        if v["instType"] == "SWAP"
        and v["state"] == "live"
        and v["settleCcy"] == "USDT"
        and v["ctType"] == "linear"
        and v["instId"].endswith("-USDT-SWAP")
    }
    assert set(j.roster(cfg)).issubset(names)
    weeks = sorted({x["week"] for x in events(cfg).values()})
    start = o.millis(weeks[0]) - 7 * w.DAY
    end = o.millis(weeks[-1])
    assert end - start < 300 * w.DAY

    def load(s):
        needed = {k for k in weeks if o.millis(k) - 7 * w.DAY >= names[s]}
        if not needed:
            return {}, {"eligible": 0}
        try:
            rows = w.feed.history(client, s, "1Dutc", start, end)
        except (ValueError, AssertionError) as exc:
            return {}, {"eligible": len(needed), "error": str(exc)[:240]}
        values = {int(row[0]): row[7] for row in rows}
        assert len(values) == len(rows)
        assert all(
            stamp % w.DAY == 0 and Decimal(amount).is_finite() and Decimal(amount) >= 0
            for stamp, amount in values.items()
        )
        sums = {k: t.weekly(values, o.millis(k)) for k in sorted(needed)}
        return {k: str(q) for k, q in sums.items() if q is not None}, {
            "eligible": len(needed),
            "days": len(values),
            "gaps": sum(q is None for q in sums.values()),
        }

    totals = {week: {} for week in weeks}
    coverage = {}
    with ThreadPoolExecutor(5) as pool:
        for i, (s, (sums, status)) in enumerate(
            zip(sorted(names), pool.map(load, sorted(names)))
        ):
            coverage[s] = status
            for k, q in sums.items():
                totals[k][s] = q
            if i % 100 == 99:
                print("Read", i + 1, "of", len(names), flush=True)
    h.save(INPUT, {"at": when, "names": names, "totals": totals, "coverage": coverage})


LABELS = (*e.q.ARMS, "prior_listed", "held_listed")


def read_input():
    if (ROOT / "summary.json").exists():
        return w.feed.archived(ROOT, INPUT.name)
    return json.loads(gzip.decompress(INPUT.read_bytes()))


def combine(active, retired, base):
    """Count an instrument at most once within a single completed week."""
    extra = {s: q for s, q in active.items() if s not in base}
    assert base.isdisjoint(retired)
    for symbol, amount in retired.items():
        if symbol in extra and Decimal(extra[symbol]) != Decimal(amount):
            raise ValueError("Overlapping weekly totals disagree")
        extra[symbol] = amount
    return extra


def evidence(cfg, source):
    listed = read_input()
    retired = t.ranking()["totals"]
    historical = w.feed.archived(w.ROOT, "okx60-prior-ranks.json.gz")["weekly"]
    base = set(j.roster(cfg))
    rows = []
    for key, v in events(cfg).items():
        s, k = v["symbol"], v["week"]
        amounts = listed["totals"][k]
        old = {sym: q for sym, q in amounts.items() if sym in base}
        assert (
            set(old)
            == set(historical[k])
            == {
                name
                for name in base
                if listed["names"][name] <= o.millis(k) - 7 * w.DAY
            }
        )
        assert Decimal(v["amount"]) == Decimal(old[s])
        original = sorted(old, key=lambda name: (-Decimal(old[name]), name))
        for i, name in enumerate(original, 1):
            rank0, volume0 = historical[k][name]
            assert rank0 == i and Decimal(old[name]) == Decimal(volume0)
        assert original.index(s) + 1 == v["rank"]
        more = combine(amounts, retired[k], base)
        rank, names = t.displaced(v, more)
        prior_tags = source["record"]["gates"][key]
        assert "prior20" in prior_tags
        rows.append(
            {
                "week": k,
                "symbol": s,
                "rank60": v["rank"],
                "verified_competitors": len(more),
                "rank_lower_bound": rank,
                "outrankers": " ".join(names),
                "held20": int("held20" in prior_tags),
                "retained": int(rank <= 20),
                "event": key,
            }
        )
    return sorted(rows, key=lambda row: (row["week"], row["symbol"], row["event"]))


def save_rows(rows):
    dest = ROOT / "okx60-rank-evidence.csv"
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    raw = stream.getvalue().encode("utf-8-sig")
    if dest.exists():
        assert dest.read_bytes() == raw
    else:
        dest.write_bytes(raw)


def settle(payload):
    import nautilus_trader
    import pandas as pd

    cfg = config()
    parent = json.loads((t.ROOT / "summary.json").read_text())
    assert parent["versions"] == [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    orig = w.feed.archived(t.ROOT, "okx60-accounts.json.gz")
    rows = evidence(cfg, orig)
    save_rows(rows)
    cache = {(s, i, z): (src, np.asarray(bars)) for s, i, z, src, bars in payload}
    proof = w.checks(cache)
    hashes = {(s, i, z): digest for s, i, z, _, digest in orig["windows"]}
    assert all(hashes[s, i, z] == digest for s, i, z, _, digest in proof)
    pair = e.a.existing()["primary"]
    frame, prices, grid, _ = w.combine(
        *(e.z.frame(item, cache, e.m.rule.market) for item in pair)
    )
    facts = e.m.features(frame, cache, True)
    keep = {q["event"] for q in rows if q["retained"]}
    decision = {q["event"] for q in rows}
    gates = {}
    for k, v in facts.items():
        assert v == orig["record"]["facts"][k]
        before = [name for name in e.q.ARMS if name in orig["record"]["gates"][k]]
        assert bool(before) == (k in decision)
        gates[k] = before + (
            [name[:-2] + "_listed" for name in before] if k in keep else []
        )
    assert decision <= set(facts)
    frames = {"primary": (frame, prices, grid, facts)}
    stats, record, groups, _ = t.r.scoped(w.evaluate, LABELS=LABELS)(
        frames, (orig["record"]["version"], gates, {})
    )
    for tag in LABELS:
        stats[tag]["pass"] = w.half_pass(stats[tag])
        if tag in e.q.ARMS:
            assert (
                record["accounts"]["primary"][tag]
                == orig["record"]["accounts"]["primary"][tag]
            )
            assert stats[tag] == parent["periods"]["primary"][tag]
        else:
            origin = {
                s: "OKX26" if s in cfg["symbols"]["old"] else "OKX34"
                for s in j.roster(cfg)
            }
            t.r.scoped(w.export, ROOT=ROOT)(
                record, groups, stats, tag, orig["events"], origin
            )
    h.save(ROOT / "okx60-accounts.json.gz", {"record": record, "windows": proof})
    out = {
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "total": stats,
        "versions": parent["versions"],
        "parent": cfg["summary"],
        "production_eligible": False,
        "training_eligible": False,
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx60-*"))]
        },
        "sources": {**parent["sources"], Path(__file__).name: o.sha(Path(__file__))},
    }
    dest = ROOT / "summary.json"
    out = json.loads(gzip.decompress(e.c.pack(out)))
    if dest.exists():
        previous = json.loads(dest.read_text())
        assert all(
            previous[k] == v for k, v in out.items() if k not in ("created_utc", "code")
        )
    else:
        dest.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def pay(cache):
    pair = e.a.existing()["primary"]
    keys = {
        e.m.rule.window(ticket)
        for _, (rows, tickets), _, _ in pair
        for ticket in tickets
        if ticket["event"] in {row["event"] for row in rows if t.r.accepts(row)}
    }
    t.r.scoped(e.z.pay, MODULE=MODULE)({key: cache[key] for key in keys})


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        if not INPUT.exists():
            capture()
        pay(
            w.feed.fetch_slices(
                {"primary": e.a.existing()["primary"]}, w.d.audit.base.History()
            )
        )

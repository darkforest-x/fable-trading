"""Only the rank competitors change, on the most recent paid six months."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal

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

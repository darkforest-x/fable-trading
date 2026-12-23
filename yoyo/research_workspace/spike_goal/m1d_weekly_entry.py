"""Expand M1-D signals only, retaining the frozen OKX listing and fee clocks.

All roster competition is determined before replay. No market bars are cached
to disk. The original 60-contract ledger is always checked independently.
"""

from __future__ import annotations

import gzip
import json
from collections import Counter
from decimal import Decimal

from . import m1d_crypto_rank as coin

li, t, o, w, r = coin.li, coin.t, coin.o, coin.w, coin.r
h, e, j = li.h, li.e, li.j
ROOT = coin.ROOT.parent / "exp-spike-m1d-weekly-entry-okx288-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_weekly_entry"
ARMS = ("orig", "held_orig", "new", "held_new", "combined", "held_combined")
RANKS = "okx288-weekly-ranks.json.gz"


def read(filename):
    if (ROOT / "summary.json").exists():
        return w.feed.archived(ROOT, filename)
    return json.loads(gzip.decompress((ROOT / filename).read_bytes()))


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    parent = coin.config()
    assert cfg["parent"] == coin.ROOT.name and cfg["summary"] == o.sha(
        coin.ROOT / "summary.json"
    )
    assert tuple(cfg["arms"]) == ARMS
    for k in (
        "risk",
        "controls",
        "gate",
        "fixed",
        "costs",
        "symbols",
        "dates_utc_exclusive",
        "listing",
        "turnover",
    ):
        assert cfg[k] == parent[k]
    return cfg


def template():
    return w.read("okx60-new-inputs.json.gz")["period"]


def rank_weeks(values, retired, old):
    """Compare exact USDT turnover over [week UTC Monday - 7 days, Monday)."""
    result = {}
    for week, amounts in values.items():
        extra = li.combine(amounts, retired.get(week, {}), old)
        added = {s: v for s, v in extra.items() if s not in amounts}
        joint = {**amounts, **added}
        ordered = sorted(joint, key=lambda s: (-Decimal(joint[s]), s))
        result[week] = {s: [i, str(joint[s])] for i, s in enumerate(ordered, 1)}
    return result


def retirements(weeks):
    """Only verified crypto contracts from the registered local retired archive."""
    out = {week: {} for week in weeks}
    used = {}
    manifest = t.inventory(t.config())
    for s, files in sorted(manifest.items()):
        wanted = [q for q in files if q[0] >= "2026-05"]
        if not wanted:
            continue
        _, stats, days = t.collect((s, wanted))
        assert not any("error" in x for x in stats.values())
        assert s in {
            "LRC-USDT-SWAP",
            "ICX-USDT-SWAP",
            "IP-USDT-SWAP",
            "TON-USDT-SWAP",
            "SPACEX-USDT-SWAP",
        }
        used[s] = stats
        for week in weeks:
            amount = t.weekly(days, o.millis(week))
            if amount is not None and s != "SPACEX-USDT-SWAP":
                out[week][s] = str(amount)
    return out, used


def roster(client, cache):
    cfg = config()
    capture = coin.coin_input()
    active = capture["names"]
    old = set(j.roster(cfg))
    weeks = sorted({b["week"] for b in template()["schedule"]})
    start = o.millis(weeks[0]) - 7 * w.DAY
    end = o.millis(weeks[-1])
    assert len(weeks) == 28 and set(capture["totals"]) <= set(weeks)

    def get(s):
        if active[s] > end - 7 * w.DAY:
            return {}
        rows = w.feed.history(client, s, "1Dutc", start, end)
        amounts = {int(v[0]): v[7] for v in rows}
        assert len(amounts) == len(rows)
        assert all(
            k % w.DAY == 0 and Decimal(v).is_finite() and Decimal(v) >= 0
            for k, v in amounts.items()
        )
        return amounts

    w.feed.fill_map(cache, sorted(active), get, workers=5)
    previous = w.feed.archived(w.ROOT, "okx60-prior-ranks.json.gz")["weekly"]
    values = {}
    for week in weeks:
        stamp = o.millis(week)
        values[week] = {}
        for s, born in sorted(active.items()):
            if born > stamp - 7 * w.DAY:
                continue
            total = t.weekly(cache[s], stamp)
            if total is None:
                raise ValueError((week, s, "incomplete days"))
            values[week][s] = str(total)
        if week in capture["totals"]:
            assert values[week] == capture["totals"][week]
        stored = previous[week]
        assert set(stored) == old.intersection(values[week])
        assert all(Decimal(values[week][s]) == Decimal(q[1]) for s, q in stored.items())
    extra, checks = retirements(weeks)
    known = t.ranking()["totals"]
    assert all(extra[k] == known[k] for k in capture["totals"])
    ranks = rank_weeks(values, extra, old)
    earlier = coin.evidence(coin.config(), t.records())
    assert all(
        ranks[x["week"]][x["symbol"]][0] == x["rank_lower_bound"] for x in earlier
    )
    count = Counter(s for k in weeks for s, (i, _) in ranks[k].items() if i <= 20)
    result = {
        "weekly": ranks,
        "names": active,
        "retired": extra,
        "checks": checks,
        "new": sorted(set(count).intersection(active) - old),
        "retired_top": sorted(set(count) - set(active)),
        "days": sum(map(len, cache.values())),
        "slots": dict(sorted(count.items())),
    }
    assert sum(count.values()) == 20 * len(weeks)
    h.save(ROOT / RANKS, result)
    return result

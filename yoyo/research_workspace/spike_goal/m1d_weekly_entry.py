"""Expand M1-D signals only, retaining the frozen OKX listing and fee clocks.

All roster competition is determined before replay. No market bars are cached
to disk. The original 60-contract ledger is always checked independently.
"""

from __future__ import annotations

import gzip
import json
import platform
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import numpy as np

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


def membership(arms, original):
    """The same first closed-bar vetoes apply to both groups before account admission."""
    labels = []
    if "prior20" in arms:
        labels.extend(["orig" if original else "new", "combined", "prior20"])
    if "held20" in arms:
        assert "prior20" in arms
        labels.extend(["held_orig" if original else "held_new", "held_combined"])
    return labels


def new_book(q, packets, arrays):
    from . import m1d_weekly_market as market

    ready, excluded, rows = market.executable(packets)["current"]
    assert set(arrays) == {v["symbol"] for v in rows}
    filename = "okx288-added-orders.json.gz"
    if (ROOT / filename).exists():
        raw = read(filename)
        assert raw["excluded"] == excluded
        book = raw["book"]
    else:
        book = r.ledger(q, ready, arrays)
        _, changes = h.actual_charges(q, book, arrays)
        assert not changes
        h.save(ROOT / filename, {"book": book, "excluded": excluded})
    assert {t["event"] for t in book["tickets"] if not t["draw"]} == {
        v["event"] for v in rows
    }
    return e.m.prepare_year(q, ready, book, arrays), book


def settle(payload):
    import nautilus_trader
    import pandas as pd

    from . import m1d_weekly_market as market

    cfg = config()
    previous = json.loads((coin.ROOT / "summary.json").read_text())
    versions = [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    docs = read("okx288-execution-inputs.json.gz")
    q = docs["period"]
    assert q["versions"] == versions == previous["versions"]
    assert q["costs"] == [e.c.MAKER, e.c.TAKER, e.c.SLIP]
    assert q["risk"] == cfg["risk"] == [e.c.CAPITAL, e.c.SLOTS, e.c.RISK, e.c.CAP]
    cache = {(s, a, b): (src, np.asarray(x)) for s, a, b, src, x in payload["old"]}
    archive = w.feed.archived(coin.ROOT, "okx60-accounts.json.gz")
    assert w.checks(cache) == docs["previous_windows"] == archive["windows"]
    pair = e.a.existing()["primary"]
    old, prices, grid, _ = w.combine(
        *(e.z.frame(item, cache, e.m.rule.market) for item in pair)
    )
    facts = e.m.features(old, cache, True)
    assert facts == archive["record"]["facts"]
    existing = (old, prices, grid, facts)
    paths = e.a.extract(
        {"primary": existing}, lambda _, ticket: cache[e.m.rule.window(ticket)][1]
    )
    raw = read("okx288-scan.json.gz")
    packets = raw["packets"]
    arrays = {s: np.asarray(a) for s, a in payload["prices"].items()}
    fresh, book = new_book(q, packets, arrays)
    paths.update(
        e.a.extract({"added": fresh}, lambda _, ticket: arrays[ticket["symbol"]])
    )
    frame = w.combine(existing, fresh)
    assert set(paths) == set(frame[3])
    roster0 = read(RANKS)
    by_id = {row["event"]: row for row in frame[0][0]}
    version, baseline, meta = w.gates(frame[3], roster0["weekly"], by_id)
    v, flags, _ = e.a.masks(paths, baseline)
    assert version == v == archive["record"]["version"]
    tags = {key: membership(arms, key in facts) for key, arms in flags.items()}
    frames = {"primary": frame}
    total, record, groups, _ = r.scoped(w.evaluate, LABELS=ARMS)(frames, (v, tags, {}))
    for tag in ARMS:
        total[tag]["pass"] = w.half_pass(total[tag])
    for tag, prior in (("orig", "prior_listed"), ("held_orig", "held_listed")):
        assert (
            record["accounts"]["primary"][tag]
            == archive["record"]["accounts"]["primary"][prior]
        )
        assert total[tag] == previous["total"][prior]
    for prefix in ("", "held_"):
        assert (
            total[prefix + "combined"]["signals"]
            == total[prefix + "orig"]["signals"] + total[prefix + "new"]["signals"]
        )
    family = {s: "original60" for s in j.roster(cfg)}
    family.update({s: "weekly_extension" for s in q["symbols"]})
    for tag in ARMS:
        r.scoped(w.export, ROOT=ROOT)(record, groups, total, tag, meta, family)
    h.save(
        ROOT / "okx288-accounts.json.gz",
        {"record": record, "events": meta, "subbars": paths},
    )
    alt = {
        "primary": {
            "book": {
                "alternative": [
                    a
                    for b in [item[0] for item in pair] + [book]
                    for a in b["alternative"]
                ]
            }
        }
    }
    checks = {
        n: {
            "decisions": sum(b["decisions"] for b in packet["batches"]),
            "clips": sum("clipped" in b for b in packet["batches"]),
            "rows": sum(len(b["rows"]) for b in packet["batches"]),
            "eligible": len(market.executable({n: packet})[n][2]),
        }
        for n, packet in packets.items()
    }
    checks["eligible_new_slots"] = sum(map(len, q["active_weeks"].values()))
    checks["cold_slots"] = sum(map(len, q["warmup_exclusions"].values()))
    checks["onboarded"] = len(q["symbols"])
    checks["funding_prints"] = sum(len(f["prints"]) for f in q["funding"].values())
    checks["overlap"] = sum(f["payments"]["overlap"] for f in docs["proof"].values())
    out = {
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "parent": cfg["summary"],
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "total": total,
        "checks": checks,
        "exit_audit": w.x.details(total, frames, alt, record),
        "versions": versions,
        "vectorbt": v,
        "training_eligible": False,
        "production_eligible": False,
        "files": {
            f.name: o.sha(f)
            for f in [ROOT / "config.json", *sorted(ROOT.glob("okx288-*"))]
        },
        "sources": {
            **previous["sources"],
            Path(market.__file__).name: o.sha(Path(market.__file__)),
            Path(__file__).name: o.sha(Path(__file__)),
        },
    }
    dest = ROOT / "summary.json"
    out = json.loads(gzip.decompress(e.c.pack(out)))
    if dest.exists():
        stored = json.loads(dest.read_text())
        assert all(
            stored[k] == v for k, v in out.items() if k not in ("code", "created_utc")
        )
    else:
        dest.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def pay(payload):
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "settle"],
        input=e.c.pack(payload),
        check=True,
    )


def run():
    from . import m1d_weekly_market as mk

    config()
    book = (
        read(RANKS) if (ROOT / RANKS).exists() else roster(w.d.audit.base.History(), {})
    )
    market = mk.Market(mk.jobs(book))
    with ThreadPoolExecutor(2) as pool:
        warm = pool.submit(market.run, "warm")
        market.run("months")
        done, count = warm.result()
        if done != count:
            raise RuntimeError(market.errors)
    windows = mk.scan_windows(market)
    if mk.checked(market, windows)[0] != len(windows):
        raise RuntimeError(market.errors)
    packets = mk.replay(market)
    spans = mk.needed(market, packets)

    def monthly(shift):
        return sorted(
            {
                (s, m)
                for s, a, b in spans
                for m in mk.months(a + shift, b)
                if m <= "2026-11"
            }
        )

    with ThreadPoolExecutor(2) as pool:
        files = pool.submit(market.run, "months", monthly(0))
        funded = pool.submit(market.run, "fees", monthly(289 * o.FIVE))
        old = w.feed.fetch_slices({"primary": e.a.existing()["primary"]}, market.rest)
        files.result()
        done, count = funded.result()
        if done != count:
            raise RuntimeError(market.errors)
    if mk.checked(market, spans)[0] != len(spans):
        raise RuntimeError(market.errors)
    pay(mk.settlement(market, packets, mk.rates(market, spans), old))


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        run()

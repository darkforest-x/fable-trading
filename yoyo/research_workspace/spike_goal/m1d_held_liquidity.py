"""Earlier, separate replication of the fixed M5 shape in prior-week liquid names.

Recover the same published M5 intervals and original NautilusTrader tickets.
A disclosed post-selection check, never a substitute for the primary test.
"""

from __future__ import annotations

import gzip
import json
import platform
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import numpy as np

from . import m1d_m5_hold as a

w, h, r, c, o, m = a.w, a.h, a.r, a.c, a.o, a.m
ROOT = a.ROOT.parent / "exp-spike-m1d-held-liquidity-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_held_liquidity"
ARMS = ("prior20", "held20")
DAY = w.DAY
START, END = map(o.millis, ("2023-05-15", "2024-06-01"))


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parent"] == a.ROOT.name and cfg["parent_config"] == o.sha(
        a.ROOT / "config.json"
    )
    assert cfg["inspected_30m"] == o.sha(a.ROOT / "okx60-result.json.gz")
    assert tuple(cfg["arms"]) == ARMS
    parent = a.config()
    for k in ("fixed", "dates_utc_exclusive", "risk", "costs", "controls"):
        assert cfg[k] == parent[k]
    return cfg


def volumes():
    """UTC day quote volume, with cross-checks on two overlapping rank weeks."""
    client = w.d.audit.base.History()
    previous = w.feed.archived(w.ROOT, "okx60-prior-ranks.json.gz")
    expected = w.feed.config()["symbols"]
    assert set(expected) == set(previous["daily"])
    daily = {}

    def load(s):
        first = previous["daily"][s]["first"]
        if first >= END:
            daily[s] = {}
            return
        raw = w.feed.history(client, s, "1Dutc", START, END)
        values = {int(row[0]): row[7] for row in raw}
        assert len(raw) == len(values) and START <= min(values) < END
        assert sorted(values) == list(range(min(values), END, DAY))
        assert all(Decimal(v).is_finite() and Decimal(v) >= 0 for v in values.values())
        assert min(values) <= first and max(values) == END - DAY
        daily[s] = values

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(load, expected))
    return {s: daily[s] for s in expected}


def old():
    packets = m.prior("signals")
    books = m.prior("orders")
    periods = m.prior("inputs")["periods"]
    accounts = w.feed.archived(m.ROOT, "okx26-clock-accounts.json.gz")["accounts"]
    groups = {}
    for n in h.KEYS:
        feed, _ = m.rule.parent.upper.quote.lb.executable(packets[n])
        rows = m.rule.parent.sample("prior", feed["batches"], -1)
        book = books[n]["book"]
        groups[n] = (
            (
                book,
                (rows, book["tickets"]),
                periods[n]["funding"],
                accounts[n]["m15_edge_reject"],
            ),
            None,
        )
    return groups


def earlier():
    root = a.EARLY

    def load(name):
        return w.feed.archived(root, "okx34-" + name + ".json.gz")

    groups = old()
    packets = load("signals")
    periods = load("inputs")["periods"]
    accounts = load("accounts")["accounts"]
    for n in groups:
        group = w.feed.right_group(
            periods[n], packets[n], load(n + "-orders")["book"], accounts[n]["all60"]
        )
        assert groups[n][0][0]["window"] == group[0]["window"]
        groups[n] = (groups[n][0], group)
    return groups


def weeks(raw):
    """Rank only the prior seven complete UTC trading days for each NY Monday."""
    seen = w.feed.archived(w.ROOT, "okx60-prior-ranks.json.gz")
    assert set(raw) == set(seen["daily"])
    for s, values in raw.items():
        if not values:
            assert seen["daily"][s]["first"] >= END
        else:
            assert sorted(values) == list(range(min(values), END, DAY))
    available = {s: v for s, v in raw.items() if v}
    output = {}
    for t in range(START + 7 * DAY, END, 7 * DAY):
        week = datetime.fromtimestamp(t / 1000, timezone.utc).date().isoformat()
        output[week] = w.ranked(available, week)
    overlap = seen["weekly"].keys() & output.keys()
    assert len(overlap) == 2 and all(seen["weekly"][k] == output[k] for k in overlap)
    return output


def market(book, tickets, rates, cache):
    """Reconstruct marks on native holding intervals, not orders or barriers.

    Only prints after entry can affect P&L. Price a payment at the last closed
    M5 mark, post it at the next observed close, and reconcile each paid leg.
    """
    start, end = book["window"]
    grid = np.arange(start - 288 * o.FIVE, end + o.FIVE, o.FIVE)
    marks = {}
    for t in tickets:
        s, i, j = t["symbol"], t["i"], t["last"]
        if s not in marks:
            marks[s] = (np.full(len(grid), np.nan), np.zeros(len(grid)))
        price, _ = marks[s]
        x = cache[m.rule.window(t)][1][-(j - i + 1) :]
        assert np.array_equal(x[:, 0] + o.FIVE, grid[i : j + 1])
        assert t["time"] == grid[i] and x[0, 4] == t["price"]
        piece = price[i : j + 1]
        assert (np.isnan(piece) | (piece == x[:, 4])).all()
        piece[:] = x[:, 4]
    for s, (price, rate) in marks.items():
        records = rates[s]["prints"]
        stamps = np.asarray([p[0] for p in records])
        before = grid.searchsorted(stamps, side="right") - 1
        after = grid.searchsorted(stamps)
        selected = (before >= 0) & (after < len(grid))
        rows = [
            v
            for v, i, j, keep in zip(records, before, after, selected)
            if keep and np.isfinite(price[i]) and np.isfinite(price[j])
        ]
        if rows:
            _, _, posted = h.cash_marks(rows, grid, price)
            rate[:] = posted
    for t in tickets:
        price, rate = marks[t["symbol"]]
        i = t["i"]
        for leg in t["legs"]:
            j = grid.searchsorted(leg["exit_time"], side="right")
            assert i < j <= leg["j"] + 1
            cost = t["side"] * np.dot(price[i + 1 : j], rate[i + 1 : j]) / t["risk"]
            assert abs(cost - leg["funding"]) < 1e-9
            assert (
                abs(leg["gross"] - leg["fees"] - leg["friction"] - cost - leg["net"])
                < 1e-7
            )
    return marks, grid


def restore(item, cache):
    from types import SimpleNamespace

    engine = SimpleNamespace(
        rule=SimpleNamespace(market=market, parent=m.rule.parent), features=m.features
    )
    return r.scoped(w.restore, m=engine)(item, cache)


def settle(payload):
    import nautilus_trader
    import pandas as pd

    cfg = config()
    early = json.loads((a.EARLY / "summary.json").read_text())
    assert early["versions"] == [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    raw = {
        s: {int(k): v for k, v in table.items()}
        for s, table in payload["daily"].items()
    }
    ranked = weeks(raw)
    cache = {(s, k, z): (src, np.asarray(x)) for s, k, z, src, x in payload["marks"]}
    frames, receipts = {}, {}
    for n, pair in earlier().items():
        (left, first), (right, second) = [restore(item, cache) for item in pair]
        frames[n] = w.combine(left, right)
        receipts[n] = {
            "book": {"alternative": first["alternative"] + second["alternative"]}
        }
    facts = {k: v for *_, f in frames.values() for k, v in f.items()}
    rows = {v["event"]: v for (rs, _), *rest in frames.values() for v in rs}
    version, baseline, meta = w.gates(facts, ranked, rows)
    paths = a.extract(frames, lambda n, t: cache[m.rule.window(t)][1])
    prev = a.read("okx34-subbars.json.gz")
    assert all(paths[key] == v for key, v in prev.items())
    gating = a.masks(paths, baseline)
    assert version == gating[0] == early["vectorbt"]
    result, record, groups, curves = r.scoped(w.evaluate, LABELS=ARMS)(frames, gating)
    periods = {}
    for n in h.KEYS:
        scores = r.scoped(h.summarize, ARMS=ARMS)(
            (n,), groups, record["accounts"], curves
        )
        for v in scores.values():
            v["pass"] = w.half_pass(v)
        periods[n] = scores
    family = {s: "OKX34" if s in a.config()["symbols"] else "OKX26" for s in raw}
    for tag in ARMS:
        r.scoped(w.export, ROOT=ROOT)(record, groups, result, tag, meta, family)
    h.save(
        ROOT / "okx60-accounts.json.gz",
        {
            "record": record,
            "subbars": paths,
            "events": meta,
            "windows": w.checks(cache),
        },
    )
    h.save(ROOT / "okx60-ranks.json.gz", {"daily": raw, "weekly": ranked})
    out = {
        "total": result,
        "periods": periods,
        "passed": result["held20"]["pass"],
        "exit_audit": w.x.details(result, frames, receipts, record),
        "checks": {
            "windows": len(cache),
            "parent_accounts": len(frames) * 2 * len(h.GROUPS),
            "events": len(paths),
            "weeks": len(ranked),
            "nonempty": sum(bool(v) for v in raw.values()),
        },
        "parents": {
            v.name: o.sha(v / "summary.json") for v in (m.ROOT, h.ROOT, a.ROOT, w.ROOT)
        },
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path,
                [
                    __file__,
                    a.__file__,
                    w.__file__,
                    w.feed.__file__,
                    h.__file__,
                    m.__file__,
                    m.rule.__file__,
                    c.__file__,
                ],
            )
        },
        "versions": early["versions"],
        "vectorbt": version,
        "risk": cfg["risk"],
        "costs": cfg["costs"],
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx60-*"))]
        },
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "training_eligible": False,
        "production_eligible": False,
    }
    summary = ROOT / "summary.json"
    out = json.loads(gzip.decompress(c.pack(out)))
    if summary.exists():
        before = json.loads(summary.read_text())
        assert all(
            before[k] == v for k, v in out.items() if k not in ("created_utc", "code")
        )
    else:
        summary.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def pay(daily, cache):
    marks = [
        [s, int(i), int(j), src, v.tolist()]
        for (s, i, j), (src, v) in sorted(cache.items())
    ]
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "settle"],
        input=c.pack({"daily": daily, "marks": marks}),
        check=True,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pay(volumes(), w.feed.fetch_slices(earlier(), w.d.audit.base.History()))

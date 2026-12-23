"""One time-valid selection of liquid M1-D shorts from the registered 60 swaps.

.venv/bin/python -m yoyo.research_workspace.spike_goal.m1d_prior_turnover
Original NautilusTrader parents and per-leg costs are immutable. Only the
previous full week's confirmed quote volume changes admission to the ledger.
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
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np

from . import m1d_turnover_input as feed

b, o, h, m, d = feed.b, feed.o, feed.h, feed.m, feed.d
r, c, x = b.r, b.c, b.x
ROOT = feed.ROOT
MODULE = "yoyo.research_workspace.spike_goal.m1d_prior_turnover"
LABELS = ("all60", "prior20")
DAY = feed.DAY
NAMES = ("prior", "winter", "summer", "preceding", "primary")
read = r.scoped(x.unpack, ROOT=ROOT)


def ranked(amounts, week):
    """Rank seven confirmed 1Dutc volCcyQuote rows ending Monday at 00 UTC."""
    end = o.millis(week)
    assert datetime.fromtimestamp(end / 1000, timezone.utc).weekday() == 0
    dates = range(end - 7 * DAY, end, DAY)
    totals = {}
    for sym, values in amounts.items():
        if not all(day in values for day in dates):
            if min(values) <= dates[0]:
                raise ValueError((sym, week, "Incomplete prior trading week"))
            continue
        totals[sym] = sum(Decimal(values[t]) for t in dates)
    return {
        s: [i + 1, str(totals[s])]
        for i, s in enumerate(sorted(totals, key=lambda s: (-totals[s], s)))
    }


def previous_weeks(volumes):
    assert all(not gaps for _, gaps in volumes.values())
    values = {s: v for s, (v, _) in volumes.items()}
    assert set(values) == set(feed.config()["symbols"])
    start, stop = map(o.millis, ("2024-05-20", "2026-12-01"))
    weeks = [
        datetime.fromtimestamp(t / 1000, timezone.utc).date().isoformat()
        for t in range(start, stop, DAY * 7)
    ]
    result = {w: ranked(values, w) for w in weeks}
    meta = {
        s: {
            "first": min(v),
            "bars": len(v),
            "sha": hashlib.sha256(json.dumps(sorted(v.items())).encode()).hexdigest(),
        }
        for s, v in values.items()
    }
    return {
        "daily": meta,
        "weekly": result,
        "source": d.data.ENDPOINT,
        "bar": "1Dutc",
        "column": "volCcyQuote",
    }


def allow(high, close, edge, position):
    """Use the last M15 high, M15 close, box upper and strictly prior weekly rank."""
    return (high >= edge) & (close < edge) & (position >= 1) & (position <= 20)


def gates(features, weeks, events):
    assert events.keys() >= features.keys()
    facts = {}
    for key, v in features.items():
        row = events[key]
        day = o.millis(row["week"])
        assert day <= row["t"] < day + 8 * DAY and row["t"] < row["entry_time"]
        rank, volume = weeks[row["week"]].get(row["symbol"], [0, None])
        facts[key] = {
            "symbol": row["symbol"],
            "week": row["week"],
            "rank": rank,
            "amount": volume,
            "t": row["t"],
            "input": [v[9], v[1], v[8], rank],
        }
    script = """
import sys,json,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_prior_turnover import allow
x=np.asarray(json.load(sys.stdin),dtype=float)
gate=vbt.IndicatorFactory(input_names=['high15','cl15','upper','position'],output_names=['ok'])
v=gate.from_apply_func(allow).run(*x.T).ok
print(json.dumps([vbt.__version__,v.to_numpy().reshape(-1).tolist()]))
"""
    rows = [v["input"] for v in facts.values()]
    out = subprocess.check_output(
        [str(Path.home() / ".local/bin/vectorbt-python"), "-c", script],
        input=json.dumps(rows).encode(),
    )
    version, screen = json.loads(out)
    assert [allow(*v) for v in rows] == screen
    tags = {}
    for key, passed in zip(facts, screen):
        hi, cl, edge, _ = facts[key]["input"]
        tags[key] = ["all60"] if hi >= edge > cl else []
        if passed:
            assert tags[key]
            tags[key].append("prior20")
    return version, tags, facts


def scan(fx, reference, recovery):
    """Only the separate 34 need new native decisions for the last six months."""
    cfg = feed.config()
    build, desk, paper = o.load_adapter()
    market, doc = feed.ready(fx, reference, recovery)
    q = doc["period"]
    assert q["symbols"] == cfg["other"] and q["minimum_stop"] == paper.MIN_STOP_FRACTION
    query = deepcopy(q)
    query["symbols"] = [d.REFERENCE, *q["symbols"]]
    h.stamp(r.memory(desk, market), query)
    doc["schedule"] = query["schedule"]
    h.save(ROOT / "okx60-new-inputs.json.gz", doc)
    path = ROOT / "okx60-new-signals.json.gz"
    if path.exists():
        packets = read(path.name)
    else:
        raw = h.scan({"second": query}, {"second": market}, build, desk)
        packets = x.strip_benchmark(raw, cfg["other"])
        h.save(path, packets)
    assert [v["feed_sha"] for v in query["schedule"]] == [
        v["feed_sha"] for v in packets["second"]["batches"]
    ]
    assert all(
        row["symbol"] in cfg["other"]
        for v in packets["second"]["batches"]
        for row in v["rows"]
    )
    return m.prices({"second": market}, {"second": q}, packets)["second"]


def fresh(prices):
    import nautilus_trader
    import pandas as pd

    q = read("okx60-new-inputs.json.gz")["period"]
    packet = read("okx60-new-signals.json.gz")["second"]
    assert q["versions"] == [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    assert q["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP] == feed.config()["risk"]
    assert q["costs"] == [c.MAKER, c.TAKER, c.SLIP]
    ready, excluded = x.precision(m.rule.parent.upper.quote.lb.executable)(packet)
    data = {s: np.asarray(v) for s, v in prices.items()}
    path = ROOT / "okx60-new-orders.json.gz"
    if path.exists():
        receipt = read(path.name)
        book = receipt["book"]
        series, changes = h.actual_charges(q, book, data)
        assert not changes
        changes = receipt["corrections"]
    else:
        book = x.ledger(q, ready, data)
        series, changes = h.actual_charges(q, book, data)
    audit = h.exact_assessment(q, ready, book, data, series)
    h.save(
        path,
        {
            "book": book,
            "corrections": changes,
            "excluded": excluded,
            "reference": audit,
        },
    )
    frame = m.prepare_year(q, ready, book, data)
    return frame, book


def restore(item, cache):
    """Rebuild marked paths from paid native positions, with no new matching."""
    book, (rows, tickets), rates, prior = item
    included = {v["event"] for v in rows if r.accepts(v)}
    selected = [t for t in tickets if t["event"] in included]
    marks, grid = m.rule.market(book, selected, rates, cache)
    facts = m.features((rows, selected), cache, True)
    assert set(facts) == included
    eligible = {k for k, v in facts.items() if v[9] >= v[8] > v[1]}
    baseline = [t for t in selected if t["event"] in eligible]
    for key, orders in m.rule.parent.chain.cc.groups(baseline):
        actual = c.allocate(orders, marks, grid)
        assert actual == prior[key], (
            key,
            book["window"],
            actual["end"],
            prior[key]["end"],
        )
    return ((rows, selected), marks, grid, facts), book


def combine(left, right):
    """Use a single cash balance and capacity, never sum the two portfolios."""
    ((a, x0), px, grid, old), ((b0, y), py, times, new) = left, right
    assert np.array_equal(grid, times) and px.keys().isdisjoint(py)
    assert old.keys().isdisjoint(new)
    assert {r["symbol"] for r in a}.isdisjoint({r["symbol"] for r in b0})
    return ((a + b0, x0 + y), {**px, **py}, grid, {**old, **new})


def half_pass(item):
    a = item["all"]
    return bool(
        a["trades"] >= 8
        and 100 * a["win"] > 65 * a["trades"]
        and a["net"] > 0
        and a["max_dd"] <= 0.35
        and item["matched"]["end"]
        > (item["random1"]["end"] + item["random2"]["end"]) / 2
    )


def evaluate(frames, gating):
    version, tags, _ = gating

    def masks(facts):
        return version, {k: tags[k] for k in facts}

    proxy = SimpleNamespace(vector_masks=masks, parent=m.rule.parent)
    return r.scoped(m.portfolio, rule=proxy)(frames, LABELS)


def export(records, groups, results, tag, info, family):
    """Export the continuous 1,000 U ledger with the exact rank before each order."""
    with TemporaryDirectory() as folder:
        raw = Path(folder) / "ledger.csv"

        def keep(row):
            return tag in records["gates"].get(row["event"], [])

        subs = {n: {"far_room": v[tag]} for n, v in records["accounts"].items()}
        r.scoped(h.export, replay=SimpleNamespace(accepts=keep))(
            raw, tuple(groups), groups, subs, results[tag]["all"]
        )
        with raw.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
    rows[0] += ["原始分组", "上周成交额USDT", "上周排名", "上周截止UTC", "入选前20"]
    for row in rows[1:]:
        key = row[-1]
        meta = info[key]
        row[0] = "最后半年" if row[12][:10] >= "2026-06-01" else "历史比较"
        row.extend(
            [
                family[row[2]],
                meta["amount"],
                meta["rank"],
                meta["week"] + "T00:00:00Z",
                int("prior20" in records["gates"][key]),
            ]
        )
    text = io.StringIO()
    csv.writer(text).writerows(rows)
    path = ROOT / ("okx60-" + tag + ".csv")
    payload = text.getvalue().encode("utf-8-sig")
    if path.exists():
        assert path.read_bytes() == payload
    else:
        path.write_bytes(payload)


def assess(history, recent, cache, weekly):
    """Merge books before admissions; compare each year with its own starting cash."""
    frames, receipts = {}, {}
    for name, (one, two) in history.items():
        left, original = restore(one, cache)
        right, other = restore(two, cache) if two is not None else recent
        frames[name] = combine(left, right)
        receipts[name] = {
            "book": {"alternative": original["alternative"] + other["alternative"]}
        }
    assert tuple(frames) == NAMES
    facts = {k: v for _, _, _, f in frames.values() for k, v in f.items()}
    events = {row["event"]: row for g, _, _, _ in frames.values() for row in g[0]}
    gating = gates(facts, weekly, events)
    total, record, groups, curves = evaluate(frames, gating)
    for item in total.values():
        del item["pass"]
    calc = r.scoped(h.summarize, ARMS=LABELS)
    periods = {}
    for name, names in (
        ("first_year", NAMES[:2]),
        ("second_year", NAMES[2:4]),
        ("last_half", NAMES[4:]),
    ):
        res = calc(names, groups, record["accounts"], curves)
        if len(names) == 1:
            for v in res.values():
                v["pass"] = half_pass(v)
        periods[name] = res
    separate, new_record, _, _ = evaluate({"primary": recent[0]}, gating)
    for v in separate.values():
        v["pass"] = half_pass(v)
    periods["new_34_alone"] = separate
    # Gates and matched controls must not depend on whether capital was available.
    for tag in LABELS:
        assert {
            i["event"] for i in new_record["accounts"]["primary"][tag]["independent"]
        } <= {i["event"] for i in record["accounts"]["primary"][tag]["independent"]}
    stress = x.details(total, frames, receipts, record)
    extra = x.details(
        separate, {"primary": recent[0]}, {"primary": {"book": recent[1]}}, new_record
    )
    return total, periods, stress, extra, record, new_record, gating[2], groups


def settle(payload):
    cfg = feed.config()
    old = feed.existing()
    recent = fresh(payload["prices"])
    cache = {
        (s, a, z): (origin, np.asarray(y)) for s, a, z, origin, y in payload["marks"]
    }
    proof = read("okx60-old-marks.json.gz")
    assert proof == checks(cache)
    weekly = read("okx60-prior-ranks.json.gz")["weekly"]
    total, periods, stress, extra, record, new_record, info, groups = assess(
        old, recent, cache, weekly
    )
    family = {s: "OKX26" if s in cfg["old"] else "OKX34" for s in cfg["symbols"]}
    for tag in LABELS:
        export(record, groups, total, tag, info, family)
    h.save(
        ROOT / "okx60-accounts.json.gz",
        {"merged": record, "new_only": new_record, "events": info},
    )
    packets = read("okx60-new-signals.json.gz")["second"]["batches"]
    q = read("okx60-new-inputs.json.gz")["period"]
    out = {
        "total": total,
        "periods": periods,
        "exit_audit": stress,
        "new_34_exit_audit": extra,
        "passed": all(res["prior20"]["pass"] for res in periods.values()),
        "risk": cfg["risk"],
        "costs": cfg["costs"],
        "parents": cfg["parents"],
        "checks": {
            "prior_books": sum(v is not None for pair in old.values() for v in pair),
            "prior_account_reconciliations": 4
            * sum(v is not None for pair in old.values() for v in pair),
            "windows": len(cache),
            "new_packets": len(packets),
            "clips": sum("clipped" in q for q in packets),
            "new_decisions": sum(q["decisions"] for q in packets),
            "new_before_room": len(recent[0][0][0]),
            "new_eligible": len(recent[0][3]),
            "weeks": len(weekly),
        },
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx60-*"))]
        },
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path,
                [
                    __file__,
                    feed.__file__,
                    b.__file__,
                    x.__file__,
                    d.__file__,
                    b.hist.__file__,
                    h.__file__,
                    r.__file__,
                    m.__file__,
                    c.__file__,
                    m.rule.__file__,
                ],
            )
        },
        "versions": q["versions"],
        "vectorbt": record["version"],
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "training_eligible": False,
        "production_eligible": False,
    }
    out = json.loads(gzip.decompress(c.pack(out)))
    path = ROOT / "summary.json"
    if path.exists():
        prior = json.loads(path.read_text())
        assert all(
            prior[k] == v for k, v in out.items() if k not in ("created_utc", "code")
        )
    else:
        path.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def checks(cache):
    return [
        [
            s,
            int(a),
            int(z),
            src,
            hashlib.sha256(arr.astype("<f8").tobytes()).hexdigest(),
        ]
        for (s, a, z), (src, arr) in sorted(cache.items())
    ]


def pay(prices, cache):
    h.save(ROOT / "okx60-old-marks.json.gz", checks(cache))
    marks = [
        [s, int(a), int(z), src, arr.tolist()]
        for (s, a, z), (src, arr) in sorted(cache.items())
    ]
    payload = c.pack({"marks": marks, "prices": prices})
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "settle"],
        input=payload,
        check=True,
    )


def run():
    cfg = feed.config()
    fx = feed.extension(o.load_adapter()[1])
    ref, turnover, tails = {}, {}, {}
    with ThreadPoolExecutor(8) as pool:
        tasks = [pool.submit(fx.collect, k) for k in ("hours", "months", "fees")]
        quarters = pool.submit(
            feed.fill_map, ref, cfg["other"], partial(feed.quarter, fx)
        )
        daily = pool.submit(
            feed.fill_map, turnover, cfg["symbols"], partial(feed.daily, fx.client), 3
        )
        btc = pool.submit(feed.benchmark, fx)
        marks = pool.submit(feed.fetch_slices, feed.existing(), fx.client)
        for j in tasks:
            j.result()
        recovery = b.hist.repair(fx)
        feed.fill_map(tails, cfg["other"], partial(feed.end_patch, fx), 2)
        daily.result()
        h.save(ROOT / "okx60-prior-ranks.json.gz", previous_weeks(turnover))
        quarters.result()
        feed.verify(fx, ref, tails)
        pay(scan(fx, btc.result(), recovery), marks.result())


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        run()

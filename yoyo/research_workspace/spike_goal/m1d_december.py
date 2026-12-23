"""Historical check on complete December UTC days outside the 54-month ledger.

Keep all market bars in memory. The original pinned Swift replay, matching
and NautilusTrader orders run separately for the two original symbol groups.
"""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import m1d_m5_paths as v

e, w, h, r, o, c = v.e, v.w, v.h, v.r, v.o, v.c
a, m = e.a, e.m
ROOT = v.ROOT.parent / "exp-spike-m1d-december-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_december"
ARMS = e.q.ARMS
read = r.scoped(w.x.unpack, ROOT=ROOT)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    parent = v.config()
    assert cfg["summary"] == o.sha(v.ROOT / "summary.json")
    assert cfg["parent"] == v.ROOT.name and tuple(cfg["arms"]) == ARMS
    assert cfg["dates_utc_exclusive"][0] == parent["dates_utc_exclusive"][-1]
    assert cfg["symbols"] == w.feed.config()["symbols"]
    for field in ("fixed", "risk", "costs", "controls"):
        assert cfg[field] == parent[field]
    return cfg


def periods():
    desk = o.load_adapter()[1]
    source = (
        m.prior("inputs")["periods"]["first"],
        w.read("okx60-new-inputs.json.gz")["period"],
    )
    start, end = map(o.millis, ("2026-12-01", "2026-12-23"))
    out = {}
    for name, template in zip(h.KEYS, source):
        q = {
            k: template[k]
            for k in ("first", "symbols", "minimum_stop", "costs", "risk", "versions")
        }
        q["windows"] = {"prior": [start, end]}
        q["schedule"] = list(
            r.scoped(h.earlier.schedule, WINDOWS=q["windows"])(desk, q["first"])
        )
        assert all(not b["missing"] for b in q["schedule"])
        q["spans"] = {
            s: {"left": start, "end": end, "first_week": q["schedule"][0]["start"]}
            for s in q["symbols"]
        }
        out[name] = q
    return out


def fetch_prices(qs, cache):
    client = w.d.audit.base.History()

    def job(key):
        _, s, k, left, end = key
        result = h.data.local(s, k, left, end)
        if result is None:
            result = h.data.api(client, s, k, left, end)
        h.data.check(result[0], left, end, h.data.STEPS[k])
        return result

    w.feed.fill_map(cache, list(h.limits(qs)), job, workers=5)
    return h.provenance(qs, cache)


def paid_rates(client, s, start, end):
    """No rated proxy. Require a realized print from OKX at each funding slot."""
    cursor = end + 1
    rows = {}
    while cursor > start:
        records = h.data.fetch(
            client, w.feed.FUND, {"instId": s, "after": cursor, "limit": 100}
        )
        assert records and int(records[-1]["fundingTime"]) < cursor
        for item in records:
            stamp = int(item["fundingTime"])
            assert stamp < cursor and item["instId"] == s
            if stamp >= start:
                assert stamp not in rows and item["realizedRate"]
                rows[stamp] = float(item["realizedRate"])
        cursor = int(records[-1]["fundingTime"])
    times = sorted(rows)
    assert times[0] == start and times[-1] == end
    assert all(t % o.FIVE == 0 and np.isfinite(rows[t]) for t in times)
    assert ((np.diff(times) > 0) & (np.diff(times) <= 8 * m.rule.HOUR)).all()
    return [[t, rows[t]] for t in times]


def auxiliary(qs, cache):
    """Recompute pre-week ranks and reconcile the adjoining original funding prints."""
    client = w.d.audit.base.History()
    start, end = qs["first"]["windows"]["prior"]
    weeks = sorted({b["week"] for part in qs.values() for b in part["schedule"]})
    left, right = o.millis(weeks[0]) - 7 * w.DAY, o.millis(weeks[-1])
    prior = {
        **m.rule.funding()["primary"],
        **w.read("okx60-new-inputs.json.gz")["period"]["funding"],
    }

    def load(s):
        daily = w.feed.history(client, s, "1Dutc", left, right)
        assert [int(x[0]) for x in daily] == list(range(left, right, w.DAY))
        rates = paid_rates(client, s, start, end)
        tick = prior[s]["ticks"][-1]
        assert tick[0] == start and abs(tick[1] - rates[0][1]) < 1e-14
        return {int(x[0]): x[7] for x in daily}, rates

    w.feed.fill_map(cache, config()["symbols"], load, workers=4)
    daily = {s: d for s, (d, _) in sorted(cache.items())}
    ranked = {t: w.ranked(daily, t) for t in weeks}
    previous = w.feed.archived(w.ROOT, "okx60-prior-ranks.json.gz")["weekly"]
    assert weeks[0] == max(previous) and ranked[weeks[0]] == previous[weeks[0]]
    return {
        "daily": daily,
        "weekly": ranked,
        "rates": {s: x[1] for s, x in cache.items()},
    }


def prepare(qs, markets, info):
    build, desk, paper = o.load_adapter()
    cfg = config()
    assert len(markets) == 2
    for n, part in qs.items():
        assert part["minimum_stop"] == paper.MIN_STOP_FRACTION
        assert part["windows"]["prior"] == list(
            map(o.millis, cfg["dates_utc_exclusive"])
        )
        part["funding"] = {
            s: {"ticks": info["rates"][s], "prints": info["rates"][s]}
            for s in part["symbols"]
        }
    h.save(
        ROOT / "okx60-December-inputs.json.gz",
        {"periods": qs, "rank": info, "funding_api": w.feed.FUND},
    )
    context = deepcopy(qs)
    context["second"]["symbols"].insert(0, w.d.REFERENCE)
    for k in h.data.STEPS:
        key = w.d.REFERENCE, k
        markets["second"][key] = markets["first"][key]
    for n, part in context.items():
        h.stamp(r.memory(desk, markets[n]), part)
    name = "okx60-December-native.json.gz"
    file = ROOT / name
    if file.exists():
        packets = read(name)
    else:
        packets = h.scan(context, markets, build, desk)
        w.x.strip_benchmark({"second": packets["second"]}, qs["second"]["symbols"])
        h.save(file, packets)
    for n, packet in packets.items():
        assert packet["symbols"] == qs[n]["symbols"]
        assert [x["feed_sha"] for x in packet["batches"]] == [
            x["feed_sha"] for x in context[n]["schedule"]
        ]
    return m.prices(markets, qs, packets)


def pay(prices):
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "settle"],
        input=c.pack(prices),
        check=True,
    )


def native(qs, packets, prices, versions):
    frames, receipts = {}, {}
    for n, part in qs.items():
        assert versions == part["versions"]
        assert part["risk"] == config()["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP]
        assert part["costs"] == [c.MAKER, c.TAKER, c.SLIP]
        executable = m.rule.parent.upper.quote.lb.executable
        source = w.x.precision(executable) if n == "second" else executable
        feed, excluded = source(packets[n])
        arrays = {s: np.asarray(x) for s, x in prices[n].items()}
        filename = "okx60-December-" + n + "-orders.json.gz"
        if (ROOT / filename).exists():
            item = read(filename)
            book = item["book"]
        else:
            ledger = w.x.ledger if n == "second" else r.ledger
            book = ledger(part, feed, arrays)
        _, changes = h.actual_charges(part, book, arrays)
        assert not changes
        item = {"book": book, "exclusions": excluded}
        h.save(ROOT / filename, item)
        receipts[n] = item
        rows = m.rule.parent.sample("prior", feed["batches"], -1)
        assert {x["event"] for x in rows} == {
            t["event"] for t in book["tickets"] if not t["draw"]
        }
        for row in rows:
            m.rule.parent.upper.verify(
                row, *part["windows"]["prior"], part["minimum_stop"]
            )
        frames[n] = m.prepare_year(part, feed, book, arrays)
    return frames, receipts


def partial_metrics(monthly):
    assert list(monthly) == ["2026-12"]
    return {"complete_calendar_months": 0, "six_month_windows": 0}


def partial_evaluation():
    from types import SimpleNamespace

    replay = SimpleNamespace(summarize=r.scoped(h.summarize, rolling=partial_metrics))
    engine = SimpleNamespace(rule=m.rule, portfolio=r.scoped(m.portfolio, h=replay))
    return r.scoped(w.evaluate, LABELS=ARMS, m=engine)


def short_export(accounts, groups, total, tag, meta, family):
    import tempfile

    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        r.scoped(w.export, ROOT=folder)(accounts, groups, total, tag, meta, family)
        name = "okx60-" + tag + ".csv"
        payload = (
            (folder / name)
            .read_bytes()
            .replace("最后半年,".encode(), "12月前22天,".encode())
        )
        dst = ROOT / name
        if dst.exists():
            assert dst.read_bytes() == payload
        else:
            dst.write_bytes(payload)


def settle(prices):
    import platform

    import nautilus_trader
    import pandas as pd

    cfg = config()
    versions = [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    source = read("okx60-December-inputs.json.gz")
    qs = source["periods"]
    packets = read("okx60-December-native.json.gz")
    frames, receipt = native(qs, packets, prices, versions)
    paths = a.extract(frames, lambda n, t: np.asarray(prices[n][t["symbol"]]))
    frame = w.combine(frames["first"], frames["second"])
    rows = frame[0][0]
    facts = frame[-1]
    assert set(paths) == set(facts)
    assert paths, "No room events, do not score an empty screen"
    version, baseline, meta = w.gates(
        facts, source["rank"]["weekly"], {t["event"]: t for t in rows}
    )
    gating = a.masks(paths, baseline)
    assert gating[0] == version
    total, accounts, groups, _ = partial_evaluation()({"december": frame}, gating)
    family = {
        s: tag for n, tag in zip(h.KEYS, ["OKX26", "OKX34"]) for s in qs[n]["symbols"]
    }
    for tag, values in total.items():
        del values["pass"]
        short_export(accounts, groups, total, tag, meta, family)
    h.save(
        ROOT / "okx60-December-accounts.json.gz",
        {"record": accounts, "subbars": paths, "events": meta},
    )
    alt = {
        "december": {
            "book": {
                "alternative": [
                    t for item in receipt.values() for t in item["book"]["alternative"]
                ]
            }
        }
    }
    checks = {
        n: {
            "pre_room": len(part[0][0]),
            "room": len(part[-1]),
            "clips": sum("clipped" in b for b in packets[n]["batches"]),
            "decisions": sum(b["decisions"] for b in packets[n]["batches"]),
        }
        for n, part in frames.items()
    }
    out = {
        "total": total,
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
        "exit_audit": w.x.details(total, {"december": frame}, alt, accounts),
        "parent": cfg["summary"],
        "versions": versions,
        "vectorbt": version,
        "production_eligible": False,
        "training_eligible": False,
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
                    a.__file__,
                    h.__file__,
                    m.__file__,
                    c.__file__,
                    w.__file__,
                    r.__file__,
                    w.x.__file__,
                    w.feed.__file__,
                ],
            )
        },
    }
    doc = ROOT / "summary.json"
    out = json.loads(gzip.decompress(c.pack(out)))
    if doc.exists():
        old = json.loads(doc.read_text())
        assert all(
            old[k] == value
            for k, value in out.items()
            if k not in ("code", "created_utc")
        )
    else:
        doc.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        qs = periods()
        pay(prepare(qs, fetch_prices(qs, {}), auxiliary(qs, {})))

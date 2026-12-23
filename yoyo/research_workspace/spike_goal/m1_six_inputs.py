"""Assemble OKX BTC and ETH in RAM and replay the locked desktop M15 scanner.

Archive minutes supply 5m bars only after grid validation. Replace failed
months with native OKX bars. No candle writes and no inferred funding prints.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import m1_four_backward as z
from . import m1d_december as dec
from . import m1d_regime as regime
from . import m1d_transfer_data as d
from . import m1d_turnover_input as feed

f, x, o, b, c = z.f, z.x, z.o, z.b, z.c
mk = f.mk
ROOT = x.ROOT.parent / "exp-spike-m1-six-okx2-20261223-v1"
CORE = regime.CORE
DAY = regime.DAY
LEFT, END = map(o.millis, ("2020-01-01", "2026-12-23"))
PHASES = ("strong_up", "pullback", "high_range", "strong_down", "bounce", "low_range")
STEP = 28800000


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    for parent in (x.ROOT, z.ROOT, regime.ROOT):
        assert cfg["parents"][parent.name] == o.sha(parent / "summary.json")
    q, _ = z.config()
    assert cfg["entries"] == q["entries"]["locked"]
    assert cfg["plan"] == q["plans"]["locked"]["common"]
    assert all(cfg[k] == q[k] for k in ("risk", "costs", "seed", "controls"))
    assert cfg["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP]
    assert [cfg["costs"][k] for k in ("maker", "taker", "market_slippage")] == [
        c.MAKER,
        c.TAKER,
        c.SLIP,
    ]
    assert list(CORE) == cfg["symbols"] and list(map(o.millis, cfg["dates"])) == [
        LEFT,
        END,
    ]
    return cfg


def inputs():
    client, archive = d.audit.base.History(), d.audit.base.History()
    months = list(mk.h.funding.months(LEFT, END))
    with ThreadPoolExecutor(5) as net, ThreadPoolExecutor(5) as bulk:
        five, minutes, rates, hours, days, tail = {}, {}, {}, {}, {}, {}
        for s in CORE:
            days[s] = net.submit(feed.history, client, s, "1Dutc", LEFT, END)
            tail[s] = net.submit(dec.paid_rates, client, s, o.millis("2026-11-30"), END)
            for m in months:
                if "2021-09" <= m <= "2026-11":
                    minutes[s, m] = bulk.submit(d.zip_five, archive, s, m)
                    if m == "2021-09" or m >= "2022-01":
                        rates[s, m] = bulk.submit(d.one_rate, (s, m))
                else:
                    a, h = mk.boundary(m)
                    five[s, m] = net.submit(
                        native_month, client, s, max(a, LEFT), min(h, END)
                    )
            for k in ["1H", "4H"]:
                for y in range(2020, 2027):
                    a, h = o.millis(f"{y}-01-01"), o.millis(f"{y + 1}-01-01")
                    hours[s, k, y] = net.submit(
                        d.data.api, client, s, k, a, min(END, h)
                    )
        for (s, m), task in minutes.items():
            if task.exception():
                five[s, m] = net.submit(native_month, client, s, *mk.boundary(m))
    return prepare(client, five, minutes, hours, days, rates, tail)


def native_month(client, s, a, h):
    return d.data.api(client, s, "5m", a, h)[0]


def prepare(client, five, minutes, hours, days, rates, tail):
    cache, meta, paid, daily = {}, {}, {}, {}
    for s in CORE:
        chunks = []
        info = meta[s] = {
            "native_months": [],
            "minute_zips": {},
            "rates": {},
            "verified_buckets": 0,
        }
        for m in mk.h.funding.months(LEFT, END):
            left, end = mk.boundary(m)
            if (s, m) in five:
                arr = five[s, m].result()
                info["native_months"].append(m)
            else:
                arr, _, digest, disputed = minutes[s, m].result()
                info["minute_zips"][m] = digest
                arr = arr.copy()
                for t in disputed:
                    exact = native_month(client, s, int(t), int(t) + o.FIVE)
                    assert len(exact) == 1 and exact[0, 0] == t
                    arr[np.searchsorted(arr[:, 0], t)] = exact[0]
                    info["verified_buckets"] += 1
            d.data.check(arr, max(LEFT, left), min(END, end), o.FIVE)
            chunks.append(arr)
        cache[s, "5m"] = (np.vstack(chunks),)
        for k in ["1H", "4H"]:
            cache[s, k] = (
                np.vstack([hours[s, k, y].result()[0] for y in range(2020, 2027)]),
            )
        for k, step in d.data.STEPS.items():
            a = cache[s, k][0]
            d.data.check(a, LEFT, END, step)
            info[k] = [len(a), f.digest(a)]
        daily[s] = days[s].result()
        info["daily"] = hashlib.sha256(json.dumps(daily[s]).encode()).hexdigest()
        old = json.loads((regime.ROOT / "summary.json").read_text())["daily_inputs"][s]
        assert info["daily"] == old["sha256"]
        stamps = {}
        for (name, m), task in sorted(rates.items()):
            if name != s or "2021-10" <= m <= "2021-12":
                continue
            rows, url, digest = task.result()
            info["rates"][url] = digest
            for t, v in rows:
                mk.h.funding.f.merge(stamps, t, v)
        for t, v in tail[s].result():
            mk.h.funding.f.merge(stamps, t, v)
        paid[s] = sorted(stamps.items())
        assert len({t // STEP for t in stamps}) == len(stamps)
    return cache, meta, paid, daily


def labels(rows):
    """Month-start trend, completed 20-day move and 200-day range as of UTC day open."""
    monthly = regime.months(rows)
    data = np.asarray([r[:5] for r in rows], dtype=float)
    out = {}
    for i in range(1, len(data) + 1):
        t = int(data[i - 1, 0]) + DAY
        m = regime.utc_month(t)
        trend = monthly.get(m, {}).get("trend", "unknown")
        if trend == "unknown":
            out[t] = "unknown"
            continue
        assert i >= 220
        delta = data[i - 1, 4] - data[i - 21, 4]
        v = data[i - 200 : i]
        midpoint = (v[:, 2].max() + v[:, 3].min()) / 2
        if trend == "up":
            out[t] = "strong_up" if delta > 0 else "pullback"
        elif trend == "down":
            out[t] = "strong_down" if delta < 0 else "bounce"
        else:
            out[t] = "high_range" if data[i - 1, 4] >= midpoint else "low_range"
    return out


def scan(cache):
    """Use both symbols as tradable, preserving BTC as desk benchmark as well."""
    build, desk, paper = o.load_adapter()
    fw = f.r.memory(desk, cache)
    first = {s: {k: LEFT for k in d.data.STEPS} for s in CORE}
    windows = {"prior": [LEFT, END]}
    calendar = f.r.scoped(mk.h.earlier.schedule, WINDOWS=windows)
    jobs = list(calendar(fw, first))
    active = [b for b in jobs if not b["missing"]]
    packet = {
        "windows": windows,
        "symbols": list(CORE),
        "first": first,
        "minimum_stop": paper.MIN_STOP_FRACTION,
        "batches": [],
    }
    meta = f.r.ctx.p.archive(f.family.receipts.SOURCE, f.family.payer.CONTEXT)["fixed"][
        "native"
    ]
    single = f.r.ctx.single.scan

    def one(exe, fw, symbols, batch):
        result = single(exe, fw, symbols, batch)
        if batch.get("prefix_check"):
            clipped = single(exe, fw, symbols, batch, True)
            assert clipped["rows"] == [
                r for r in result["rows"] if r["t"] <= batch["prefix_check"]
            ]
        return dict(batch, **result)

    with tempfile.TemporaryDirectory() as tmp:
        exe = f.r.ctx.h.native(
            build, Path(tmp) / "single", f.r.ctx.single.chart.source(), meta, False
        )
        f.h.stamp(fw, dict(packet, schedule=active))
        f.r.ctx.half.run(active, packet, exe, fw, fn=one)
    for batch in packet["batches"]:
        batch["rows"] = [
            v
            for v in batch["rows"]
            if v["arm"] == "V4.2" and v["model"].startswith("M1-")
        ]
    f.r.ctx.radar.decisions(packet["batches"], fw, paper.MIN_STOP_FRACTION, windows)
    _, rows, excluded = f.standard(packet)
    audit = {
        "calendar": len(jobs),
        "warmup_excluded": len(jobs) - len(active),
        "first_week": active[0]["week"],
        "through": active[-1]["cutoff"],
        "evaluated": sum(a["decisions"] for a in packet["batches"]),
        "prefix_tests": sum("prefix_check" in a for a in active),
        "engine": meta,
        "schedule": [[a["week"], a["monday"], a["feed_sha"]] for a in active],
        "rejections": dict(
            Counter(
                v.get("skip", "eligible") for a in packet["batches"] for v in a["rows"]
            )
        ),
        "excluded": excluded,
    }
    return rows, audit


def admissions(rows, cache, daily, weeks):
    cfg = config()
    states = {s: labels(daily[s]) for s in CORE}
    selected = []
    for v in rows:
        facts = b.feature(v, cache[v["symbol"], "5m"][0], weeks)
        k = b.RULES.index(cfg["entries"][v["model"][-1]])
        active = b.gates(*np.asarray(facts["bits"], dtype=bool), k)
        state = states[v["symbol"]][v["t"] // DAY * DAY]
        selected.append(
            dict(
                v,
                admitted=bool(active),
                stage=state,
                prev_rank=facts["rank"],
                gate=b.RULES[k],
            )
        )
    return selected, {
        s: dict(Counter(v[t] for t in v if t < END)) for s, v in states.items()
    }


def recoveries(cache):
    """The parent book also uses the separate upper-box recovery detector for D."""
    build, desk, paper = o.load_adapter()
    fw = f.r.memory(desk, cache)
    first = {s: {k: LEFT for k in d.data.STEPS} for s in CORE}
    windows = {"prior": [LEFT, END]}
    calendar = f.r.scoped(mk.h.earlier.schedule, WINDOWS=windows)
    jobs = [job for job in calendar(fw, first) if not job["missing"]]
    q = {
        "windows": windows,
        "symbols": list(CORE),
        "first": first,
        "minimum_stop": paper.MIN_STOP_FRACTION,
        "schedule": jobs,
    }
    f.h.stamp(fw, q)
    packet = f.h.scan({"both": q}, {"both": cache}, build, desk)["both"]
    trade, excluded = f.family.m.rule.parent.upper.quote.lb.executable(packet)
    rows = f.family.m.rule.parent.sample("prior", trade["batches"], -1)
    assert len(rows) == len({v["event"] for v in rows})
    return rows, {
        "native": packet["native"],
        "excluded": excluded,
        "count": len(rows),
        "prefix_tests": sum("prefix_check" in a for a in jobs),
    }

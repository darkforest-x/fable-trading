"""Reprice only changed exit contracts on frozen, matched V4.2 orders.

The original price windows end at the last fill. Each trial instead receives
the full precommitted horizon. Actual and matched tickets are keyed together.
The only execution engine used here is the project's independent Nautilus adapter.
"""

from __future__ import annotations

import gzip
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import m1_four_joint as j

b, f, c, o, cap = j.b, j.f, j.c, j.o, j.r.cap
ROOT = f.ROOT.parent / "exp-spike-m1-four-exits-okx82-20261223-v1"


def config():
    q = json.loads((ROOT / "config.json").read_text())
    h = json.loads((j.ROOT / "summary.json").read_text())
    assert o.sha(j.ROOT / "summary.json") == q["parent_hash"]
    assert all(q[k] == j.config()[k] for k in ("dates", "risk", "controls", "costs"))
    assert q["entries"] == {
        "locked": h["selected"]["profit"],
        "selective": dict(h["selected"]["profit"], D="original"),
        "retrospective": h["insample"]["profit"],
    }
    for base in (j.ROOT, f.ROOT):
        parent = json.loads((base / "summary.json").read_text())
        assert all(o.sha(base / k) == v for k, v in parent["files"].items())
    assert h["parent"] == o.sha(f.ROOT / "summary.json")
    return q, h


def span(t):
    s, left, _ = b.rule.window(t)
    return s, left, t["time"] + (t["end_i"] - t["i"]) * o.FIVE


def source(entries):
    old = b.old_parts()[0]
    wide = f.prior.groups()
    facts = f.read("okx82-expanded-records.json.gz")["features"]
    data = {}
    for n in f.HALVES:
        parts = [*old[n], b.expanded(n), *wide[n][1:]]
        rows = [
            v
            for z in parts
            for v in z[1][0]
            if any(
                b.qualifies(v, facts[v["event"]], policy) for policy in entries.values()
            )
        ]
        keep = {v["event"] for v in rows}
        tickets, meta, rates, alt = [], {}, {}, {}
        for book, (_, orders), fees, _ in parts:
            for t in orders:
                if t["event"] not in keep:
                    continue
                s = t["symbol"]
                assert rates.setdefault(s, fees[s])["ticks"] == fees[s]["ticks"]
                meta[cap.key(t)] = book["instruments"][s]
                tickets.append(t)
            alt.update(
                {cap.key(t): t for t in book["alternative"] if t["event"] in keep}
            )
        assert len(meta) == len(tickets) and len(keep) == len(rows)
        assert keep == {t["event"] for t in tickets if not t["draw"]}
        data[n] = (rows, tickets, meta, rates, alt, parts[0][0]["window"])
    return data, wide, facts


def warm():
    q, _ = config()
    data, wide, _ = source(q["entries"])
    names = f.config()["extra"]
    periods = f.tr.periods({"symbols": names}, f.a.read(f.a.RANKS))
    keys = {
        span(t)
        for packet in data.values()
        for t in packet[1]
        if t["symbol"] not in names
    }

    def first():
        m = f.mk.Market(periods[0])
        m.run(
            "months",
            sorted(
                {
                    (s, mo)
                    for s, i, e in keys
                    for mo in f.mk.months(i, e)
                    if mo <= "2026-11"
                }
            ),
        )
        return f.old_marks(m, keys)

    def more(n, period):
        m = f.mk.Market(period)
        m.run("months")
        return f.wider(m, n, wide[n])

    with ThreadPoolExecutor(3) as pool:
        left = pool.submit(first)
        rest = {n: pool.submit(more, n, p) for n, p in zip(f.HALVES, periods)}
        return left.result(), {n: z.result() for n, z in rest.items()}


def prepare(packet, old, extra, facts, weeks):
    """Verify pins through original exits, then keep the original horizon, including post-exit marks."""
    rows, tickets, meta, rates, alt, (start, end) = packet
    pins = {(s, i, e): sig for s, i, e, _, sig in f.read("okx82-marks.json.gz")}
    by_id = {v["event"]: v for v in rows}
    grid = np.arange(start - 288 * o.FIVE, end + o.FIVE, o.FIVE)
    arrays, market = {}, {}
    tasks = defaultdict(list)
    checked = set()
    for t in tickets:
        s, left, right = span(t)
        info = meta[cap.key(t)]
        if s in extra:
            raw = extra[s]
            if s not in checked:
                assert f.digest(raw) == info["ohlc_sha256"]
                checked.add(s)
            i, k = raw[:, 0].searchsorted([left, right])
            x = raw[i:k]
        else:
            x = old[s, left, right][1]
            key = b.rule.window(t)
            assert f.digest(x[: (key[2] - left) // o.FIVE]) == pins[key]
        assert np.array_equal(x[:, 0], np.arange(left, right, o.FIVE))
        if not t["draw"]:
            v = by_id[t["event"]]
            assert v["entry_time"] == t["time"] and v["entry"] == t["price"]
            observed = b.feature(v, x, weeks)
            assert observed == {
                k: a for k, a in facts[t["event"]].items() if k != "rules"
            }
        if s not in arrays:
            offset = (info["start"] - start) // o.FIVE
            tax = b.rule.parent.chain.d.rc.e.rates_for(rates[s]["ticks"], grid[offset:])
            arrays[s] = np.full((len(grid), 4), np.nan)
            market[s] = (arrays[s][:, 3], np.pad(tax, (offset, 0)))
        i, k = t["i"], t["end_i"] + 1
        y = x[-(k - i) :]
        assert np.array_equal(grid[i:k], y[:, 0] + o.FIVE) and t["price"] == y[0, 4]
        a = arrays[s][i:k]
        assert (np.isnan(a) | (a == y[:, 1:5])).all()
        a[:] = y[:, 1:5]
        price, rate = market[s]
        for leg in t["legs"]:
            stop = grid.searchsorted(leg["exit_time"], side="right")
            tax = (
                t["side"] * np.dot(price[i + 1 : stop], rate[i + 1 : stop]) / t["risk"]
            )
            assert abs(tax - leg["funding"]) < 1e-9
        tasks[s, info["digits"], info["audit"].get("quote_scale", 1)].append(t)
    jobs = []
    for (s, digits, scale), orders in tasks.items():
        # Exclude only gaps outside all planned holding windows. No live order spans a gap.
        valid = np.zeros(len(grid), dtype=bool)
        for t in orders:
            valid[t["i"] : t["end_i"] + 1] = True
        ix = np.flatnonzero(valid)
        jobs.append(
            (s, digits, scale, orders, ix, grid[ix], arrays[s][ix], market[s][1][ix])
        )
    frame = ((rows, tickets), market, grid, {k: facts[k] for k in by_id})
    return frame, alt, jobs


def targets(t, extension, digits):
    mid, far = t["targets"]
    new = round(far + 2 * extension * (far - mid), digits)
    assert min(mid, new) > 0 and t["side"] * (new - mid) > 0
    return [mid, new]


def native(frame, orders, s, tick, protection, path):
    from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

    assert protection in ("fee", "entry", "stop")
    policy = ExitPolicy(
        opposite_hour_exit=False,
        round_trip_cost=0.0,
        target_from_entry=True,
        target_breakeven=protection != "stop",
        breakeven_includes_cost=protection == "fee",
        intrabar_path=path,
        monotone_segments=True,
        fill_maker_fee=c.MAKER,
        fill_taker_fee=c.TAKER,
    )
    rows, fills, audit = run_native(
        frame,
        np.full(len(frame), np.nan),
        np.zeros(len(frame)),
        pd.DataFrame(orders),
        policy,
        tick=tick,
        symbol=s.split("-")[0],
    )
    assert len(rows) == len(orders) == audit[
        "native_fixed_target_accounting_checked"
    ] and len(fills) == 2 * len(rows)
    return rows


def settle(job):
    """Batch different far targets as distinct parents. Weight is applied only after both legs settle."""
    (s, digits, scale, orders, ix, times, arr, rates), protection, extensions = job
    assert np.isfinite(arr).all()
    frame = pd.DataFrame(
        arr,
        index=pd.to_datetime(times, unit="ms", utc=True),
        columns=["open", "high", "low", "close"],
    )
    parents, legs, identity = {}, {}, {}
    for num, t in enumerate(orders):
        a, z = ix.searchsorted([t["i"], t["end_i"]])
        assert ix[z] - ix[a] == z - a == t["end_i"] - t["i"]
        for ext in extensions:
            key = f"T{num}-{ext}"
            identity[key] = (ext, t)
            p = {k: t[k] for k in ["price", "risk", "side"]}
            p.update(i=int(a), end_i=int(z))
            parents[key] = p
            for leg, limit in enumerate(targets(t, ext, digits)):
                legs.append(
                    {
                        "trade_id": f"{key}/{leg}",
                        "parent_id": key,
                        "entry_i": int(a),
                        "end_i": int(z),
                        "side": t["side"],
                        "entry": t["price"],
                        "risk": t["risk"],
                        "stop": t["stop"],
                        "target_price": limit,
                    }
                )
    tick = float(f"1e-{digits}")
    if scale == 10**digits:
        frame, legs = cap.integer_book(frame, legs, scale)
        tick = 1
    elif scale != 1:
        frame, legs, tick, new_scale = cap.binary_book(frame, legs, digits)
        assert new_scale == scale
    main = native(frame, legs, s, tick, protection, "OHLC")
    flags = set(main.loc[main.ambiguous != 0, "parent_id"])
    other = {key: dict(parents[key]) for key in sorted(flags)}
    if flags:
        inv = native(
            frame,
            [v for v in legs if v["parent_id"] in flags],
            s,
            tick,
            protection,
            "OLHC",
        )
        c.reconcile(other, cap.restore_quotes(inv, scale), times, arr[:, 3], rates)
    c.reconcile(parents, cap.restore_quotes(main, scale), times, arr[:, 3], rates)

    def convert(table):
        out = []
        for k, p in table.items():
            ext, t = identity[k]
            legs = sorted(p["legs"], key=lambda x: x["key"])
            for m, leg in enumerate(legs):
                leg["j"] = int(ix[leg["j"]])
                leg["key"] = f"{t['event']}/{t['draw']}/{m}"
            out.append([protection, ext, t["event"], t["draw"], legs])
        return out

    return convert(parents), convert(other)


def replay(n, jobs, q):
    path = ROOT / f"okx82-{n}-legs.json.gz"
    checks = [
        [s, d, k, len(ts), f.digest(np.column_stack([times, x, rates]))]
        for s, d, k, ts, ix, times, x, rates in jobs
    ]
    if path.exists():
        data = json.loads(gzip.decompress(path.read_bytes()))
        assert (
            data["checks"] == checks
            and data["config"] == o.sha(ROOT / "config.json")
            and data["adapter"] == o.sha(Path(__file__))
        )
        return data
    tasks = [
        (job, p, [e for e in q["extensions"] if p != "fee" or e])
        for job in jobs
        for p in q["protect"]
    ]
    tasks.sort(key=lambda x: -len(x[0][4]))
    data = {
        "checks": checks,
        "config": o.sha(ROOT / "config.json"),
        "adapter": o.sha(Path(__file__)),
        "main": [],
        "other": [],
    }
    with ProcessPoolExecutor(max_workers=5) as pool:
        for i, (base, alt) in enumerate(pool.map(settle, tasks, chunksize=1), 1):
            data["main"].extend(base)
            data["other"].extend(alt)
            if i % 40 == 0:
                print(n, i, len(tasks), len(data["main"]), flush=True)
    assert len(data["main"]) == sum(len(job[3]) for job in jobs) * (
        len(q["protect"]) * len(q["extensions"]) - 1
    )
    f.h.save(path, data)
    return data


def build(old, extra):
    q, prior = config()
    assert b.engines() == prior["versions"]
    data, _, facts = source(q["entries"])
    _, weeks = b.ranks()
    for n in f.HALVES:
        _, _, jobs = prepare(data[n], old, extra[n], facts, weeks)
        replay(n, jobs, q)


send = j.r.scoped(b.send, MODULE="yoyo.research_workspace.spike_goal.m1_exit_native")
if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["evaluate"]:
        j.r.scoped(b.receive, complete=build)()
    else:
        send(*warm())

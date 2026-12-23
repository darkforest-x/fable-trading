"""Reapply the locked upper recovery once on the preceding full OKX year.

.venv/bin/python -m yoyo.research_workspace.spike_goal.m1d_prior_year
Keep observations and settlement separate, plus complete linked controls.
Earlier market bars are never written to a local store.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import early_history as earlier
from . import early_rates as funding
from . import m1d_rewind as replay
from . import observe as o

data, rule, c, signal = replay.data, replay.rule, replay.c, replay.signal
ROOT = replay.ctx.p.ROOT / "exp-spike-m1d-prior-year-okx26-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_prior_year"
KEYS = ("first", "second")
ARMS = ("base", "far_room")
GROUPS = ("all", "matched", "random1", "random2")


def config():
    conf = json.loads((ROOT / "config.json").read_text())
    assert o.sha(Path(replay.__file__)) == conf["parent_module"]
    prior, _ = replay.config()
    assert conf["selection"] == prior["selection_sha256"]
    assert conf["rule"] == prior["rule"] == "far_room"
    assert conf["risk"] == prior["risk"]
    return conf


def frames(fw, conf):
    template = data.source()
    dates = list(map(o.millis, conf["dates_utc_exclusive"]))
    assert dates[0] < dates[1] < dates[2] == template["windows"]["prior"][0]
    periods = {}
    for name, start, end in zip(KEYS, dates, dates[1:]):
        q = {
            k: template[k]
            for k in ("first", "symbols", "minimum_stop", "costs", "risk", "versions")
        }
        q["windows"] = {"prior": [start, end]}
        schedule = replay.scoped(earlier.schedule, WINDOWS=q["windows"])
        q["schedule"] = list(schedule(fw, q["first"]))
        q["spans"] = {}
        for b in q["schedule"]:
            for s in q["symbols"]:
                if s in b["missing"] or s in q["spans"]:
                    continue
                left = max(start, replay.ctx.p.ready(q["first"][s]["5m"]))
                q["spans"][s] = {"left": left, "end": end, "first_week": b["start"]}
        periods[name] = q
    return periods


def limits(periods):
    for label, q in periods.items():
        for k in data.STEPS:
            for s, span in q["spans"].items():
                start = earlier.capacity.warm_starts(span["first_week"])[k]
                if k == "5m":
                    start = min(start, span["left"] - 289 * o.FIVE)
                yield label, s, k, start, span["end"]


def load(periods):
    from .m1a_replay import audit

    client = audit.base.History()

    def job(key):
        _, s, period, left, end = key
        result = data.local(s, period, left, end)
        if result is None:
            result = data.api(client, s, period, left, end)
        data.check(result[0], left, end, data.STEPS[period])
        return key, result

    with ThreadPoolExecutor(5) as pool:
        return dict(pool.map(job, limits(periods)))


def costs(periods):
    """Validate full tick coverage, both joins and the previously pinned end tick."""
    tasks = set()
    for q in periods.values():
        for s, span in q["spans"].items():
            tasks.update((s, m) for m in funding.months(span["left"], span["end"]))
    raw, hashes = {}, {}
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as pool:
        for s, url, sha, rows, _ in pool.map(
            funding.fetch, [(Path(tmp), s, t) for s, t in sorted(tasks)]
        ):
            hashes[url] = sha
            for time0, rate in rows:
                funding.f.merge(raw.setdefault(s, {}), time0, rate)
    attach_rates(periods, raw)
    return hashes


def attach_rates(periods, raw):
    """Keep exact payment times and a grid copy for the native desk interface."""
    boundary = data.source()["funding"]
    for q in reversed(list(periods.values())):
        q["funding"] = {}
        for s, span in q["spans"].items():
            slots = {}
            for stamp, rate in raw[s].items():
                clock = stamp - stamp % o.FIVE
                if span["left"] <= clock <= span["end"]:
                    assert clock not in slots and stamp - clock < 60000
                    slots[clock] = (stamp, rate)
            ticks = funding.checked(
                {k: v[1] for k, v in slots.items()}, span["left"], span["end"]
            )
            prints = [[slots[k][0], v] for k, v in ticks]
            assert ticks[-1] == boundary[s]["ticks"][0]
            assert prints[-1] == boundary[s].get("prints", boundary[s]["ticks"])[0]
            q["funding"][s] = {"ticks": ticks, "prints": prints}
        boundary = q["funding"]


def cash_marks(pairs, grid, closes):
    """Mark at the last visible close and post the cash at the first mark on/after payment."""
    stamps, rates = np.asarray(pairs).T
    mask = stamps <= grid[-1]
    stamps, rates = stamps[mask], rates[mask]
    before = grid.searchsorted(stamps, side="right") - 1
    after = grid.searchsorted(stamps)
    assert min(before) >= 0 and (np.diff(stamps) > 0).all()
    amounts = rates * closes[before]
    result = np.zeros(len(grid))
    np.add.at(result, after, amounts / closes[after])
    return stamps, amounts, result


def actual_charges(q, book, arrays):
    """Preserve native fills and apply the original (entry, exit] funding convention."""
    series = {}
    for s, x in arrays.items():
        grid = x[:, 0] + o.FIVE
        series[s] = cash_marks(q["funding"][s]["prints"], grid, x[:, 4])
    audit = []
    for t in book["tickets"] + book["alternative"]:
        stamps, amounts, _ = series[t["symbol"]]
        previous = t["net_r"]
        for leg in t["legs"]:
            charge = (
                amounts[(stamps > t["time"]) & (stamps <= leg["exit_time"])].sum()
                * t["side"]
                / t["risk"]
            )
            if abs(charge - leg["funding"]) > 1e-10:
                audit.append(
                    {"leg": leg["key"], "nominal": leg["funding"], "actual": charge}
                )
                leg["net"] += leg["funding"] - charge
                leg["funding"] = charge
        t["net_r"] = sum(v["net"] for v in t["legs"]) / 2
        if abs(t["net_r"] - previous) > 1e-10:
            t["nominal_net_r"] = previous
    return series, audit


def exact_assessment(q, feed, book, arrays, series):
    def paid(ticks, grid):
        s = next(s for s, v in q["funding"].items() if v["ticks"] is ticks)
        assert np.array_equal(grid, arrays[s][:, 0] + o.FIVE)
        return series[s][2]

    adapter = SimpleNamespace(
        **dict(vars(replay.cap), e=SimpleNamespace(rates_for=paid))
    )
    return replay.scoped(replay.assess, cap=adapter)(q, feed, book, arrays)


def provenance(periods, cache):
    """Record every raw source and detect revisions on the overlapping warmups."""
    assert set(cache) == set(limits(periods))
    sets = {n: {} for n in periods}
    for key, (x, src) in cache.items():
        n, s, k, left, end = key
        data.check(x, left, end, data.STEPS[k])
        q = periods[n]
        sets[n][s, k] = (x, src)
        info = q.setdefault("bars", {}).setdefault(s, {})
        info[k] = {
            "source": src,
            "sha256": hashlib.sha256(x.astype("<f8").tobytes()).hexdigest(),
            "n": len(x),
            "left": left,
        }
        if k == "5m":
            px = x[x[:, 0] >= q["spans"][s]["left"] - 289 * o.FIVE, :5]
            info["ohlc_sha256"] = hashlib.sha256(px.astype("<f8").tobytes()).hexdigest()
    a, b = [replay.normalized(sets[k]) for k in KEYS]
    for k in a.keys() & b.keys():
        early, late = a[k][0], b[k][0]
        overlap = early[early[:, 0] >= late[0, 0]]
        if len(overlap):
            assert np.array_equal(overlap, late[: len(overlap)]), k
    return {KEYS[0]: a, KEYS[1]: b}


def stamp(fw, q):
    """Choose truncated prefixes by calendar index only, before scanning signals."""
    jobs = q["schedule"]
    for i, b in enumerate(jobs):
        start = b["start"] + (0 if b["monday"] else data.DAY)
        count = (b["cutoff"] - start) // o.QUARTER
        if i in (0, 1, len(jobs) // 2, len(jobs) // 2 + 1) and count > 2:
            b["prefix_check"] = start + count // 2 * o.QUARTER
        for attr, digest in (("cutoff", "feed_sha"), ("prefix_check", "clip_sha")):
            if attr not in b:
                continue
            raw, expiry, n = signal.radar.payload(fw, q["symbols"], b, b[attr])
            assert expiry == b["expires"] and n == len(q["symbols"]) - len(b["missing"])
            if b["monday"]:
                raw = earlier.mon.strip_prices(raw)
            b[digest] = hashlib.sha256(raw).hexdigest()


def scan(periods, markets, build, desk):
    _, template = replay.config()
    packets = {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        bridge = folder / "main.swift"
        bridge.write_text(signal.source())
        assert o.sha(bridge) == template["native"]["bridge"]
        exe = signal.radar.compile_native(
            build, folder, depth=True, bridge=bridge, transform=signal.mirror
        )
        assert o.sha(folder / "Source.swift") == template["native"]["generated"]
        for name, q in periods.items():
            feed = {k: q[k] for k in ("symbols", "first", "minimum_stop", "windows")}
            feed.update(batches=[], native=template["native"])
            fw = replay.memory(desk, markets[name])
            signal.low.packets.fixed.run(
                q["schedule"], feed, exe, fw, fn=signal.collect
            )
            for b, job in zip(feed["batches"], q["schedule"]):
                assert b["feed_sha"] == job["feed_sha"]
                b.update(job)
            signal.radar.decisions(feed["batches"], fw, q["minimum_stop"], q["windows"])
            packets[name] = feed
    return packets


def save(path, record):
    """Do not overwrite a lock with a new payload."""
    content = c.pack(record)
    if path.exists():
        assert json.loads(gzip.decompress(path.read_bytes())) == json.loads(
            gzip.decompress(content)
        ), path
    else:
        path.write_bytes(content)


def old(conf):
    original = json.loads((rule.ROOT / "config.json").read_text())
    prior = replay.ctx.p.archive(
        replay.ROOT / "okx26-m1d-rewind.json.gz", conf["parent_receipt"]
    )
    later, groups = rule.inputs(original)
    groups.pop(rule.TAIL)
    books = {"prior": prior["book"], **{k: later["recovery"][k] for k in groups}}
    previous = rule.parent.sample("prior", prior["feed"]["batches"], -1)
    groups = {"prior": (previous, prior["book"]["tickets"]), **groups}
    return books, groups


def slices(books, groups, latest=None, previous=None):
    from . import m1_five_fifteen as direct

    assert books.keys() == groups.keys()
    requests = {rule.window(t) for k, (_, ts) in groups.items() for t in ts}
    if latest is None:
        rows = [
            (None, {"symbol": s, "origin": a, "t": b}, None, None)
            for s, a, b in sorted(requests)
        ]
        latest = direct.load(rows)
    out = []
    for key in sorted(requests):
        s, lft, end = key
        if key in latest:
            x = latest[key][1]
        else:
            raw = previous[s, "5m"][0]
            i, j = raw[:, 0].searchsorted([lft, end])
            x = raw[i:j, :5]
        assert direct.valid(x, lft, end)
        out.append([s, lft, end, x.tolist()])
    return out


def account(q, group, marks, grid):
    """Reallocate each fixed arm from flat, using only its original two-leg tickets."""
    rows, tickets = group
    index = {r["event"]: r for r in rows}
    assert len(rows) == len(index)
    actual = {t["event"]: t for t in tickets if not t["draw"]}
    assert set(index) == set(actual)
    for r in rows:
        assert actual[r["event"]]["price"] == r["entry"]
        assert actual[r["event"]]["time"] == r["entry_time"] == r["t"] + o.FIVE
    records, curves = {}, {}
    for label in ARMS:
        keep = [
            t for t in tickets if label == "base" or replay.accepts(index[t["event"]])
        ]
        records[label] = {}
        curves[label] = {}
        for key, chosen in rule.parent.chain.cc.groups(keep):
            rec = c.allocate(chosen, marks, grid, sample_at=slice(None))
            curves[label][key] = (grid, rec.pop("sampled_equity"))
            records[label][key] = rec
            if key == "all":
                records[label]["independent"] = [
                    {field: t[field] for field in ("event", "matches", "net_r")}
                    for t in chosen
                ]
            if q is not None:
                ref = q[label]["accounts"][key]
                assert rec["win"] == ref["win"] and rec["trades"] == ref["trades"]
                assert max(abs(rec[f] - ref[f]) for f in ("end", "max_dd")) < 1e-9
    return records, curves


def rolling(months):
    """Overlapping realized calendar windows, never treated as independent trials."""
    values = list(months.values())
    windows = [sum(values[j : j + 6]) for j in range(len(values) - 5)]
    return {
        "positive_months": sum(v > 0 for v in values),
        "loss_months": sum(v < 0 for v in values),
        "flat_months": sum(v == 0 for v in values),
        "six_month_windows": len(windows),
        "six_month_positive": sum(v > 0 for v in windows),
        "six_month_min": min(windows),
    }


def summarize(names, groups, records, curves, continuous=True):
    original = json.loads((rule.ROOT / "config.json").read_text())
    rows = [r for n in names for r in groups[n][0]]
    index = {r["event"]: r for r in rows}
    assert len(index) == len(rows)
    tickets = {(t["event"], t["draw"]): t for n in names for t in groups[n][1]}
    assert len(tickets) == sum(len(groups[n][1]) for n in names)
    result = {}
    for arm in ARMS:
        parts = [records[n][arm] for n in names]
        record = rule.interval(parts, index, tickets, original)
        record["signals"] = sum(len(v["independent"]) for v in parts)
        if continuous:
            for group in GROUPS:
                item = rule.aggregate(
                    [v[group] for v in parts],
                    [curves[n][arm][group] for n in names],
                    index,
                )
                item.update(rolling(item["monthly"]))
                record[group] = item
            record["pass"] = rule.qualify(record)
        else:
            # The omitted development year must not masquerade as a held equity path.
            for group in GROUPS:
                record[group] = {
                    field: sum(v[group][field] for v in parts)
                    for field in ("win", "trades")
                }
                record[group]["net_by_half"] = [
                    v[group]["end"] - c.CAPITAL for v in parts
                ]
        result[arm] = record
    return result


def export(path, names, groups, records, total):
    """Write a single audit row per selected signal with exact continuous ledger amounts."""

    def utc(ms):
        return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()

    header = [
        "样本",
        "纽约周",
        "合约",
        "扫高UTC",
        "MSB时间UTC",
        "确认时间UTC",
        "确认价",
        "原箱上沿",
        "原箱中轴",
        "原箱下沿",
        "原止损",
        "确认时下沿空间R",
        "报价UTC",
        "延迟报价",
        "账户状态",
        "入场盯市权益U",
        "持仓数量",
        "初始风险金额U",
        "中轴腿平仓UTC",
        "中轴腿平仓价",
        "下沿腿平仓UTC",
        "下沿腿平仓价",
        "毛盈亏U",
        "手续费U",
        "滑点U",
        "资金费成本U",
        "净盈亏U",
        "独立净R",
        "随机1净R",
        "随机2净R",
        "事件ID",
    ]
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    scale = 1.0
    values = []
    for n in names:
        phase = (
            "选规"
            if n in ("winter", "summer")
            else "后段验证"
            if n in ("preceding", "primary")
            else "前段复核"
        )
        rows, ts = groups[n]
        account0 = records[n]["far_room"]["all"]
        fills = {x["event"]: x for x in account0["accepted"]}
        skipped = dict(account0["skips"])
        tickets = {(t["event"], t["draw"]): t for t in ts}
        selected = sorted(
            (r for r in rows if replay.accepts(r)),
            key=lambda r: (r["t"], -r["score"], r["event"]),
        )
        assert {r["event"] for r in selected} == set(fills) | set(skipped)
        for r in selected:
            key = r["event"]
            t = tickets[key, 0]
            fields = [
                phase,
                r["week"],
                r["symbol"],
                utc(r["origin"]),
                utc(r["msb"]),
                utc(r["t"]),
                r["close"],
                r["high"],
                r["mid"],
                r["low"],
                r["stop"],
                (r["close"] - r["low"]) / (r["stop"] - r["close"]),
                utc(t["time"]),
                t["price"],
            ]
            if key in fills:
                a = fills[key]
                risk = scale * a["risk"]
                fields.extend(["已成交", scale * a["equity"], scale * a["units"], risk])
                for leg in sorted(t["legs"], key=lambda x: x["key"]):
                    fields.extend([utc(leg["exit_time"]), leg["exit_price"]])
                vector = [
                    risk * sum(leg[k] for leg in t["legs"]) / 2
                    for k in ("gross", "fees", "friction", "funding", "net")
                ]
                assert abs(vector[-1] - scale * a["net"]) < 1e-8
                values.append(vector[-1])
                fields.extend(vector)
            else:
                fields.extend([skipped[key]] + [""] * 12)
            fields.extend(
                [
                    t["net_r"],
                    *[
                        tickets[key, d]["net_r"] if t["matches"] == 2 else ""
                        for d in (1, 2)
                    ],
                    key,
                ]
            )
            assert len(fields) == len(header)
            writer.writerow(fields)
        scale *= account0["end"] / c.CAPITAL
    assert len(values) == total["trades"] and sum(x > 0 for x in values) == total["win"]
    assert abs(total["net"] - sum(values)) < 1e-6
    payload = out.getvalue().encode("utf-8-sig")
    if path.exists():
        assert path.read_bytes() == payload
    else:
        path.write_bytes(payload)


def performance(fresh, older):
    conf = config()
    books, groups = old(conf)
    rates = rule.funding()
    rates["prior"] = data.source()["funding"]
    records, curves = {}, {}
    for n, group in groups.items():
        marks, grid = rule.market(books[n], group[1], rates[n], older)
        records[n], curves[n] = account(None, group, marks, grid)
    for n, (q, feed, book, arrays, ref) in fresh.items():
        rows = rule.parent.sample("prior", feed["batches"], -1)
        groups[n] = (rows, book["tickets"])
        left, right = book["window"]
        grid = np.arange(left - 288 * o.FIVE, right + o.FIVE, o.FIVE)
        market = {}
        for s, x in arrays.items():
            offset = (q["spans"][s]["left"] - left) // o.FIVE
            _, _, r = cash_marks(q["funding"][s]["prints"], grid[offset:], x[:, 4])
            market[s] = (
                np.pad(x[:, 4], (offset, 0), constant_values=np.nan),
                np.pad(r, (offset, 0)),
            )
        records[n], curves[n] = account(ref, groups[n], market, grid)
    before = (*KEYS, "prior")
    last = ("preceding", "primary")
    combined = (*before, "winter", "summer", *last)
    prior = json.loads((replay.ROOT / "summary.json").read_text())
    verify = summarize(combined[2:], groups, records, curves)
    for arm in ARMS:
        for group in GROUPS:
            a = verify[arm][group]
            b = prior["stability"][arm][group]
            assert (
                a["trades"] == b["five_half_years_n"]
                and a["win"] == b["five_half_years_wins"]
            )
            assert abs(a["end"] - b["five_half_years_end"]) < 1e-8
    result = {
        "new_year": summarize(KEYS, groups, records, curves),
        "before_selection": summarize(before, groups, records, curves),
        "outside_selection": summarize(
            (*before, *last), groups, records, curves, False
        ),
        "all": summarize(combined, groups, records, curves),
    }
    export(
        ROOT / "okx26-m1d-funded.csv",
        combined,
        groups,
        records,
        result["all"]["far_room"]["all"],
    )
    return result


def settle(blob):
    import platform

    import nautilus_trader
    import pandas as pd

    conf = config()
    frozen = rule.parent.p.archive(
        rule.parent.BASE / "okx26-mac-upper-recovery-capital.json.gz", rule.parent.PAID
    )
    for src in (
        Path(c.__file__),
        Path(replay.cap.__file__),
        o.ROOT / "yoyo/layers/l3_backtest/nautilus_independent.py",
    ):
        assert o.sha(src) == frozen["engine"]["sources"][src.name]
    periods = json.loads(
        gzip.decompress((ROOT / "okx26-prior-year-inputs.json.gz").read_bytes())
    )["periods"]
    packets = json.loads(
        gzip.decompress((ROOT / "okx26-prior-year-signals.json.gz").read_bytes())
    )
    obj = json.loads(gzip.decompress(blob))
    older = {(s, l, u): ("pinned", np.asarray(x)) for s, l, u, x in obj["marks"]}
    fresh, receipts = {}, {}
    archived = ROOT / "okx26-prior-year-orders.json.gz"
    previous = (
        json.loads(gzip.decompress(archived.read_bytes()))
        if archived.exists()
        else None
    )
    if previous is not None and (ROOT / "summary.json").exists():
        known = json.loads((ROOT / "summary.json").read_text())
        assert all(
            o.sha(ROOT / name) == digest for name, digest in known["files"].items()
        )
        assert known["sources"][Path(__file__).name] == o.sha(Path(__file__))
    for n, q in periods.items():
        assert q["versions"] == [
            platform.python_version(),
            np.__version__,
            pd.__version__,
            nautilus_trader.__version__,
        ]
        assert q["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP] == conf["risk"]
        assert q["costs"] == [c.MAKER, c.TAKER, c.SLIP]
        feed, excluded = rule.parent.upper.quote.lb.executable(packets[n])
        arrays = {s: np.asarray(x) for s, x in obj["prices"][n].items()}
        if previous is None:
            book = replay.ledger(q, feed, arrays)
            series, audit = actual_charges(q, book, arrays)
        else:
            book = previous[n]["book"]
            audit = previous[n]["funding_differences"]
            for s, x in arrays.items():
                assert (
                    hashlib.sha256(x.astype("<f8").tobytes()).hexdigest()
                    == q["bars"][s]["ohlc_sha256"]
                )
            series, changes = actual_charges(q, book, arrays)
            assert not changes
        ref = exact_assessment(q, feed, book, arrays, series)
        fresh[n] = q, feed, book, arrays, ref
        receipts[n] = {
            "funding_differences": audit,
            "book": book,
            "excluded": excluded,
            "results": ref,
        }
    save(ROOT / "okx26-prior-year-orders.json.gz", receipts)
    result = performance(fresh, older)
    result.update(
        files={
            f.name: o.sha(f)
            for f in (
                ROOT / "config.json",
                ROOT / "okx26-m1d-funded.csv",
                *sorted(ROOT.glob("okx26-prior-year-*.json.gz")),
            )
        },
        versions=frozen["versions"],
        costs=frozen["costs"],
        risk=frozen["risk"],
        sources={
            p.name: o.sha(p)
            for p in map(
                Path, [__file__, data.__file__, replay.__file__, rule.__file__]
            )
        },
        inputs=[
            conf["parent_receipt"],
            conf["selection"],
            data.native.SHA,
            rule.parent.FEED,
            rule.parent.PAID,
        ],
        verification={
            n: {
                "funding_differences": len(receipts[n]["funding_differences"]),
                "off_grid": sum(
                    1
                    for v in q["funding"].values()
                    for t, _ in v["prints"]
                    if t % o.FIVE
                ),
                "symbols": len(q["spans"]),
                "packets": len(q["schedule"]),
                "clips": sum("clipped" in b for b in packets[n]["batches"]),
                "decisions": sum(b["decisions"] for b in packets[n]["batches"]),
            }
            for n, q in periods.items()
        },
        training_eligible=False,
        production_eligible=False,
    )
    path = ROOT / "summary.json"
    result = json.loads(gzip.decompress(c.pack(result)))
    if path.exists():
        old_record = json.loads(path.read_text())
        assert all(old_record[k] == v for k, v in result.items())
    else:
        result.update(
            created_utc=datetime.now(timezone.utc).isoformat(),
            code=subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        )
        path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print("Locked prior year", result["new_year"]["far_room"]["pass"])


def run(cache=None, rates=None, latest=None, previous=None):
    conf = config()
    build, desk, paper = o.load_adapter()
    periods = frames(desk, conf)
    if rates is None:
        hashes = costs(periods)
    else:
        reference, hashes = rates
        assert reference.keys() == periods.keys()
        for n, q in periods.items():
            assert all(reference[n][k] == v for k, v in q.items())
            q["funding"] = reference[n]["funding"]
    if cache is None:
        cache = load(periods)
    markets = provenance(periods, cache)
    for n, q in periods.items():
        assert paper.MIN_STOP_FRACTION == q["minimum_stop"]
        stamp(replay.memory(desk, markets[n]), q)
    save(
        ROOT / "okx26-prior-year-inputs.json.gz",
        {"periods": periods, "archives": hashes},
    )
    if (ROOT / "okx26-prior-year-signals.json.gz").exists():
        packets = json.loads(
            gzip.decompress((ROOT / "okx26-prior-year-signals.json.gz").read_bytes())
        )
        for n, feed in packets.items():
            assert [b["feed_sha"] for b in feed["batches"]] == [
                b["feed_sha"] for b in periods[n]["schedule"]
            ]
    else:
        packets = scan(periods, markets, build, desk)
    save(ROOT / "okx26-prior-year-signals.json.gz", packets)
    prices = {}
    for n, feed in packets.items():
        prices[n] = {}
        for s in sorted(
            {r["symbol"] for r in rule.parent.sample("prior", feed["batches"], -1)}
        ):
            x = markets[n][s, "5m"][0]
            prices[n][s] = x[
                x[:, 0] >= periods[n]["spans"][s]["left"] - 289 * o.FIVE, :5
            ].tolist()
    marks = slices(*old(conf), latest, previous)
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "settle"],
        input=c.pack({"prices": prices, "marks": marks}),
        check=True,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(sys.stdin.buffer.read())
    else:
        run()

"""Transfer the frozen M1-D turnover rule to a separate, supported roster.

Keep the original clock, costs and signal gates. Reuse previously priced
symbol-weeks, and also allocate a separate account without any of those weeks.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import platform
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np

from . import m1d_annual_inputs as ai
from . import m1d_own_turnover as rv

a, sc, mk, b, h, e, o, w = ai.a, ai.sc, ai.mk, ai.b, ai.h, ai.e, ai.o, ai.w
r = a.r
ROOT = a.ROOT.parent / "exp-spike-m1d-turnover-transfer-okx22-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_turnover_transfer"
ARMS = ("unranked", "rising", "falling", "new_base", "new_rising", "new_falling")
SCAN = "okx22-scan.json.gz"
INPUTS = "okx22-inputs.json.gz"
read = r.scoped(b.read, ROOT=ROOT)
pay = r.scoped(b.pay, MODULE=MODULE)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    for module in (a, rv, b):
        assert cfg["parents"][module.ROOT.name] == o.sha(module.ROOT / "summary.json")
        parent = json.loads((module.ROOT / "config.json").read_text())
        for k in ("risk", "fixed", "costs", "controls", "gate"):
            assert cfg[k] == parent[k]
    old = a.config()
    assert cfg["dates_utc_exclusive"] == old["dates_utc_exclusive"]
    assert tuple(cfg["arms"]) == ARMS
    prior = set(b.j.roster(old))
    ranks = a.read(a.RANKS)
    assert (
        sorted(set(ranks["anchor"]) - prior - set(cfg["unsupported"])) == cfg["symbols"]
    )
    assert len(cfg["symbols"]) == 22
    return cfg


def periods(cfg, ranks):
    names = cfg["symbols"]
    roster = {
        "names": ranks["names"],
        "weekly": {k: {s: [1, None] for s in names} for k in ranks["weekly"]},
        "new": names,
    }
    return [
        r.scoped(mk.jobs, base=SimpleNamespace(template=lambda q=q: q))(roster)
        for q in a.tables().values()
    ]


def weeks(cfg, ranks, bars):
    """Cross-check the overlap before adding the previous seven complete days."""
    previous = "2025-11-17"
    freeze = cfg["freeze_utc"]
    assert freeze == min(ranks["weekly"]) == "2025-11-24"
    assert sorted(bars) == cfg["symbols"]
    amounts = {}
    for s, rows in bars.items():
        days = {int(v[0]): v[7] for v in rows}
        assert len(days) == len(rows) and all(v[8] == "1" for v in rows)
        assert all(
            o.millis("2025-11-10") <= t < o.millis(freeze)
            and t % w.DAY == 0
            and Decimal(v).is_finite()
            and Decimal(v) >= 0
            for t, v in days.items()
        )
        assert a.t.weekly(days, o.millis(freeze)) == Decimal(
            ranks["weekly"][freeze][s][1]
        )
        prior = a.t.weekly(days, o.millis(previous))
        if prior is None:
            assert ranks["names"][s] > o.millis(previous) - 7 * w.DAY
        else:
            assert ranks["names"][s] <= o.millis(previous) - 7 * w.DAY
            amounts[s] = [None, str(prior)]
    return {previous: amounts, **ranks["weekly"]}


def scan(markets):
    cfg = config()
    assert [m.q for m in markets] == periods(cfg, a.read(a.RANKS))
    proxy = SimpleNamespace(ROOT=ROOT, HALVES=a.HALVES, read=read)
    return r.scoped(sc.replay, a=proxy, SCAN=SCAN)(markets, {})


def stitch(m, s, left, end):
    """Preserve the verified middle. Verify extended lookback and last two M5 bars."""
    [(lo, hi)] = m.windows[s, "5m"]
    assert max(lo, left) < hi and end - hi == 2 * o.FIVE
    core, _ = m.done["checked", s, lo, hi]
    parts = [core[core[:, 0] >= left]]
    proof = {"scan": [lo, hi]}
    if left < lo:
        head, audit = m.done["checked", s, left, lo]
        parts.insert(0, head)
        proof["head"] = audit
    tail, src = mk.local_or_native(m.rest, s, "5m", hi, end)
    proof["tail"] = [hi, end, src]
    parts.append(tail)
    x = np.vstack(parts)
    mk.DATA.check(x, left, end, o.FIVE)
    m.done["checked", s, left, end] = (x, proof)


def funding(m, packet):
    spans = ai.needed(m, packet)
    jobs = sorted(
        {
            (s, mo)
            for s, i, j in spans
            for mo in mk.months(i + 289 * o.FIVE, j)
            if mo <= "2026-11"
        }
    )
    count, total = m.run("fees", jobs)
    if count != total:
        raise ValueError(m.errors)
    heads = [
        (s, i, m.windows[s, "5m"][0][0])
        for s, i, _ in spans
        if i < m.windows[s, "5m"][0][0]
    ]
    if any(("checked", *row) not in m.done for row in heads):
        m.run(
            "months", sorted({(s, mo) for s, i, j in heads for mo in mk.months(i, j)})
        )
        if mk.checked(m, heads)[0] != len(heads):
            raise ValueError(m.errors)
    for row in spans:
        stitch(m, *row)
    return ai.rates(m, packet)


def prepare(markets, paid, bars):
    conf = config()
    weeks(conf, a.read(a.RANKS), bars)
    inputs = {"november": bars}
    payload = {}
    doc = read(SCAN)
    for n, m, funds in zip(a.HALVES, markets, paid):
        assert m.q == doc["inputs"][n]
        inputs[n], payload[n] = ai.collect(m, doc["packets"][n], funds)
    h.save(ROOT / INPUTS, inputs)
    return payload


def slots(q):
    return {(s, k) for s, keys in q["active_weeks"].items() for k in keys}


def previous(n):
    src = a.read(sc.SCAN)
    yield (
        src["inputs"][n],
        src["packets"][n],
        a.read(f"okx288-{n}-orders.json.gz")["book"],
    )
    if n == "primary":
        extra = b.read(sc.SCAN)
        yield (
            extra["inputs"],
            extra["packets"]["current"],
            b.read("okx288-added-orders.json.gz")["book"],
        )


def reconcile(n, q, rows):
    """Require identical executable signals and OHLC for every overlapping slot."""
    events = {}
    covered = set()
    reuse = {"instruments": {}, "tickets": [], "alternative": []}
    for original, packet, book in previous(n):
        common = slots(q) & slots(original)
        assert not covered & common
        covered.update(common)
        keys = set()
        for z in mk.executable({n: packet})[n][2]:
            s = z["symbol"]
            if (s, z["week"]) not in common:
                continue
            k = z["event"]
            assert k not in events
            keys.add(k)
            events[k] = z
            instrument = book["instruments"][s]
            assert q["bars"][s]["ohlc_sha256"] == instrument["ohlc_sha256"]
            assert q["spans"][s]["left"] == instrument["start"]
            reuse["instruments"][s] = instrument
        for label in ("tickets", "alternative"):
            reuse[label].extend(v for v in book[label] if v["event"] in keys)
    assert len(covered) == {"preceding": 83, "primary": 75}[n]
    seen = {v["event"]: v for v in rows if (v["symbol"], v["week"]) in covered}
    assert seen.keys() == events.keys()
    for key, evt in events.items():
        for field in (
            "week",
            "symbol",
            "model",
            "side",
            "score",
            "t",
            "close",
            "origin",
            "msb",
            "entry_time",
            "entry",
            "levels",
            "expires",
        ):
            assert evt[field] == seen[key][field], (key, field)
    assert {v["event"] for v in reuse["tickets"] if v["draw"] == 0} == set(events)
    return covered, reuse


def fresh_only(ready, covered):
    feed = deepcopy(ready)
    for batch in feed["batches"]:
        batch["rows"] = [
            z for z in batch["rows"] if (z["symbol"], batch["week"]) not in covered
        ]
    return feed


def frame(n, q, packet, prices):
    ready, excluded, rows = mk.executable({n: packet})[n]
    covered, reuse = reconcile(n, q, rows)
    known = {v["event"] for v in reuse["tickets"]}
    all_ids = {v["event"] for v in rows}
    new = fresh_only(ready, covered)
    assert {
        z["event"]
        for z in r.c.first_events(
            [z for batch in new["batches"] for z in batch["rows"]]
        )
    } == all_ids - known
    assert set(prices) == {v["symbol"] for v in rows}
    name = f"okx22-{n}-orders.json.gz"
    if (ROOT / name).exists():
        saved = read(name)
        assert saved["excluded"] == excluded
        book = saved["book"]
    else:
        book = r.ledger(q, new, prices)
        for key in ("tickets", "alternative"):
            book[key].extend(reuse[key])
        for s, row in reuse["instruments"].items():
            book["instruments"].setdefault(s, row)
        book["reused"] = sorted(known)
    assert book["reused"] == sorted(known)
    for key in ("tickets", "alternative"):
        assert [v for v in book[key] if v["event"] in known] == reuse[key]
    assert len(book["tickets"]) == len({r.cap.key(v) for v in book["tickets"]})
    assert {v["event"] for v in book["tickets"] if not v["draw"]} == all_ids
    _, changed = h.actual_charges(q, book, prices)
    assert not changed
    h.save(ROOT / name, {"book": book, "excluded": excluded})
    return e.m.prepare_year(q, ready, book, prices), book, covered


def classify(row, passed, is_new):
    high, close, edge, sign = row
    assert list(passed) == [bool(rv.rule(*row, d)) for d in (1, -1)]
    result = ["unranked"] if high >= edge > close else []
    assert sum(passed) == int(bool(result) and bool(sign))
    result.extend(k for k, ok in zip(rv.CANDIDATES, passed) if ok)
    if is_new:
        result.extend([ARMS[3 + ARMS.index(k)] for k in result])
    return result


def screen(frames, paths, covered, turnover):
    source = {v["event"]: v for f in frames.values() for v in f[0][0]}
    assert len(source) == sum(len(f[0][0]) for f in frames.values())
    assert set(paths) == set().union(*(set(f[3]) for f in frames.values()))
    features = {}
    data = []
    for k, p in paths.items():
        v = source[k]
        s, week = v["symbol"], v["week"]
        amount = turnover[week].get(s, [0, None])[1]
        info = {"t": v["t"], "symbol": s, "week": week, "amount": amount}
        pair = rv.pair(info, turnover)
        features[k] = {**info, **pair, "new": (s, week) not in covered}
        data.append([max(p[:3]), p[5], p[6], pair["sign"] or 0])
    script = """
import json,sys,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_own_turnover import rule
x=np.asarray(json.load(sys.stdin),dtype=float)
factory=vbt.IndicatorFactory(input_names=['high','close','edge','sign'],param_names=['direction'],output_names=['ok'])
out=factory.from_apply_func(rule).run(*x.T,direction=[1,-1]).ok
print(json.dumps([vbt.__version__,out.to_numpy().tolist()]))
"""
    version, bits = json.loads(
        subprocess.check_output(
            [str(Path.home() / ".local/bin/vectorbt-python"), "-c", script],
            input=json.dumps(data).encode(),
        )
    )
    assert version == json.loads((rv.ROOT / "summary.json").read_text())["vectorbt"]
    assert len(paths) == len(bits)
    gates = {
        k: classify(v, b, features[k]["new"]) for k, v, b in zip(paths, data, bits)
    }
    return (version, gates, {}), features


def export(record, groups, total, tag, features):
    def keep(row):
        return tag in record["gates"].get(row["event"], [])

    subs = {n: {"far_room": v[tag]} for n, v in record["accounts"].items()}
    with TemporaryDirectory() as folder:
        raw = Path(folder) / "ledger.csv"
        r.scoped(h.export, replay=SimpleNamespace(accepts=keep))(
            raw, a.HALVES, groups, subs, total[tag]["all"]
        )
        with raw.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
    rows[0].extend(["前一周成交额USDT", "上周成交额USDT", "上周截止UTC", "新合约周"])
    for row in rows[1:]:
        v = features[row[30]]
        assert row[1:3] == [v["week"], v["symbol"]]
        row[0] = "前半年" if row[12][:10] < "2026-06-01" else "后半年"
        row.extend(
            [v["previous"], v["latest"], v["week"] + "T00:00:00Z", int(v["new"])]
        )
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    data = buf.getvalue().encode("utf-8-sig")
    path = ROOT / f"okx22-{tag}.csv"
    if path.exists():
        assert path.read_bytes() == data
    else:
        path.write_bytes(data)


def settle(payload):
    import nautilus_trader
    import pandas as pd

    cfg = config()
    versions = [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    doc = read(INPUTS)
    packets = read(SCAN)["packets"]
    turnover = weeks(cfg, a.read(a.RANKS), doc["november"])
    frames, receipts, paths, prior = {}, {}, {}, {}
    counts = a.scan_counts(packets)
    active = set()
    for n in a.HALVES:
        q = doc[n]["period"]
        assert q["versions"] == versions
        assert q["costs"] == [e.c.MAKER, e.c.TAKER, e.c.SLIP]
        assert q["risk"] == cfg["risk"] == [e.c.CAPITAL, e.c.SLOTS, e.c.RISK, e.c.CAP]
        prices = {s: np.asarray(x) for s, x in payload[n].items()}
        frames[n], book, prior[n] = frame(n, q, packets[n], prices)
        receipts[n] = {"book": book}
        paths.update(
            e.a.extract(
                {n: frames[n]}, lambda _, ticket, px=prices: px[ticket["symbol"]]
            )
        )
        counts[n].update(
            active=len(slots(q)),
            cold=sum(map(len, q["warmup_exclusions"].values())),
            covered=len(prior[n]),
            reused=len(book["reused"]),
        )
        active.update(slots(q))
    covered = set.union(*prior.values())
    assert all(prior[n] == slots(doc[n]["period"]) & covered for n in a.HALVES)
    assert len(covered) == 156 and len(active) == 1152
    gating, features = screen(frames, paths, covered, turnover)
    total, record, groups, curves = r.scoped(w.evaluate, LABELS=ARMS)(frames, gating)
    halves = {}
    for n in a.HALVES:
        halves[n] = r.scoped(h.summarize, ARMS=ARMS)(
            (n,), groups, record["accounts"], curves
        )
        for row in halves[n].values():
            row["pass"] = w.half_pass(row)
    audit = w.x.details(total, frames, receipts, record)
    for tag in ARMS:
        export(record, groups, total, tag, features)
    h.save(
        ROOT / "okx22-accounts.json.gz",
        {
            "record": record,
            "features": features,
            "subbars": paths,
            "previously_scanned": sorted(covered),
        },
    )
    out = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "total": total,
        "halves": halves,
        "passed": {
            tag: all(t[tag]["pass"] for t in [total, *halves.values()]) for tag in ARMS
        },
        "checks": counts,
        "exit_audit": audit,
        "coverage": {
            "slots": len(active),
            "previous": len(covered),
            "new": len(active - covered),
        },
        "versions": versions,
        "vectorbt": gating[0],
        "training_eligible": False,
        "production_eligible": False,
        "files": {
            f.name: o.sha(f)
            for f in [ROOT / "config.json", *sorted(ROOT.glob("okx22-*"))]
        },
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path,
                (
                    __file__,
                    rv.__file__,
                    a.__file__,
                    ai.__file__,
                    sc.__file__,
                    mk.__file__,
                    w.__file__,
                    e.m.__file__,
                    r.__file__,
                    h.__file__,
                ),
            )
        },
    }
    out = json.loads(gzip.decompress(e.c.pack(out)))
    dst = ROOT / "summary.json"
    if dst.exists():
        old = json.loads(dst.read_text())
        assert all(
            v == old[k] for k, v in out.items() if k not in ("code", "created_utc")
        )
    else:
        dst.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def run():
    cfg = config()
    markets = [mk.Market(q) for q in periods(cfg, a.read(a.RANKS))]
    markets[1].rest = markets[0].rest
    markets[1].static = markets[0].static
    with ThreadPoolExecutor(2) as pool:
        for m in markets:
            job = pool.submit(m.run, "warm")
            m.run("months")
            ok, n = job.result()
            expected = mk.scan_windows(m)
            if ok != n or mk.checked(m, expected)[0] != len(expected):
                raise ValueError(m.errors)
    packets = scan(markets)
    paid = [funding(m, packets[n]) for n, m in zip(a.HALVES, markets)]
    bars = (
        read(INPUTS)["november"]
        if (ROOT / INPUTS).exists()
        else {
            s: w.feed.history(
                markets[0].rest,
                s,
                "1Dutc",
                o.millis("2025-11-10"),
                o.millis("2025-11-24"),
            )
            for s in cfg["symbols"]
        }
    )
    pay(prepare(markets, paid, bars))


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        run()

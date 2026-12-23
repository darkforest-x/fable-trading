"""One fixed transfer of the two archived M1-D rules to unused instruments.

.venv/bin/python -m yoyo.research_workspace.spike_goal.m1d_transfer
No re-selection. Both rules share the same Swift decisions, NautilusTrader
tickets, executable quote and matched controls. Separate capacity allocations.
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
from pathlib import Path
from tempfile import TemporaryDirectory
from types import FunctionType, SimpleNamespace

import numpy as np

from . import m1d_transfer_data as d

m, h, r, o = d.m, d.h, d.r, d.o
c = m.c
ROOT = d.ROOT
MODULE = "yoyo.research_workspace.spike_goal.m1d_transfer"


def precision(fn):
    """SHIB uses the archived micro-price grid in both eligibility and orders."""
    assert fn in (r.cap.period, m.rule.parent.upper.quote.lb.executable)
    original = fn.__code__.co_consts
    assert original.count("PEPE-USDT-SWAP") == 1
    values = tuple("SHIB-USDT-SWAP" if v == "PEPE-USDT-SWAP" else v for v in original)
    f = FunctionType(
        fn.__code__.replace(co_consts=values),
        fn.__globals__,
        fn.__name__,
        fn.__defaults__,
        fn.__closure__,
    )
    f.__kwdefaults__ = fn.__kwdefaults__
    return f


def ledger(q, feed, arrays):
    cap = SimpleNamespace(**dict(vars(r.cap), period=precision(r.cap.period)))
    return r.scoped(r.ledger, cap=cap)(q, feed, arrays)


def report_csv(tag, record, groups, summary):
    subset = {n: {"far_room": v[tag]} for n, v in record["accounts"].items()}

    def keep(row):
        return tag in record["gates"].get(row["event"], [])

    with TemporaryDirectory() as tmp:
        src = Path(tmp) / "rows.csv"
        r.scoped(h.export, replay=SimpleNamespace(accepts=keep))(
            src, tuple(groups), groups, subset, summary["all"]
        )
        with src.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
    for row in rows[1:]:
        row[0] = "跨合约检验"
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    path = ROOT / ("okx34-" + tag + ".csv")
    raw = buf.getvalue().encode("utf-8-sig")
    if path.exists():
        assert path.read_bytes() == raw
    else:
        path.write_bytes(raw)


def unpack(name):
    return json.loads(gzip.decompress((ROOT / name).read_bytes()))


def details(parts, frames, receipts, record):
    """Reconcile all native legs and revalue ambiguous alternatives separately."""
    out = {}
    for tag in parts:
        out[tag] = {}
        for group in h.GROUPS:
            counts = {}
            contributions = {}
            ambiguous = 0
            scale = stress = 1.0
            for name, (g, market, grid, _) in frames.items():
                arm = record["accounts"][name][tag][group]
                selected = [
                    t for t in g[1] if tag in record["gates"].get(t["event"], [])
                ]
                tickets = dict(m.rule.parent.chain.cc.groups(selected))[group]
                booked = {v["event"]: v for v in arm["accepted"]}
                assert set(booked) <= {t["event"] for t in tickets}
                for t in tickets:
                    if t["event"] not in booked:
                        continue
                    weight = scale * booked[t["event"]]["risk"] / 2
                    for leg in t["legs"]:
                        k = str(leg["reason"])
                        counts[k] = counts.get(k, 0) + 1
                        contributions[k] = contributions.get(k, 0) + weight * leg["net"]
                        ambiguous += int(leg["ambiguous"])
                scale *= arm["end"] / c.CAPITAL
                alt = {r.cap.key(t): t for t in receipts[name]["book"]["alternative"]}
                other = r.cap.downside(tickets, alt)
                value = c.allocate(other, market, grid) if other != tickets else arm
                stress *= value["end"] / c.CAPITAL
            assert abs(sum(contributions.values()) - parts[tag][group]["net"]) < 1e-6
            out[tag][group] = {
                "exits": counts,
                "contribution": contributions,
                "ambiguous_legs": ambiguous,
                "stress_end": stress * c.CAPITAL,
            }
    return out


def settle(prices):
    import nautilus_trader
    import pandas as pd

    cfg = d.config()
    periods = unpack("okx34-inputs.json.gz")["periods"]
    signals = unpack("okx34-signals.json.gz")
    frames = {}
    receipts = {}
    for n, q in periods.items():
        assert q["versions"] == [
            platform.python_version(),
            np.__version__,
            pd.__version__,
            nautilus_trader.__version__,
        ]
        assert q["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP] == cfg["risk"]
        assert q["costs"] == [c.MAKER, c.TAKER, c.SLIP]
        feed, exclusions = precision(m.rule.parent.upper.quote.lb.executable)(
            signals[n]
        )
        arrays = {s: np.asarray(x) for s, x in prices[n].items()}
        name = f"okx34-{n}-orders.json.gz"
        path = ROOT / name
        if path.exists():
            saved = unpack(name)
            book = saved["book"]
            audit = saved["corrections"]
            series, drift = h.actual_charges(q, book, arrays)
            assert not drift
        else:
            book = ledger(q, feed, arrays)
            series, audit = h.actual_charges(q, book, arrays)
        ref = h.exact_assessment(q, feed, book, arrays, series)
        receipts[n] = {
            "book": book,
            "corrections": audit,
            "excluded": exclusions,
            "reference": ref,
        }
        h.save(path, receipts[n])
        frames[n] = m.prepare_year(q, feed, book, arrays)
    summary, record, groups, _ = m.portfolio(frames, tuple(cfg["arms"]))
    for n in frames:
        for group in h.GROUPS:
            prior = receipts[n]["reference"]["far_room"]["accounts"][group]
            cur = record["accounts"][n]["base"][group]
            assert cur["accepted"] == prior["accepted"]
            assert abs(cur["end"] - prior["end"]) < 1e-8
    h.save(ROOT / "okx34-accounts.json.gz", record)
    for tag in cfg["arms"]:
        report_csv(tag, record, groups, summary[tag])
    evidence = details(summary, frames, receipts, record)
    obj = {
        "result": summary,
        "exit_audit": evidence,
        "calendar": cfg["dates_utc_exclusive"],
        "checks": {
            n: {
                "decisions": sum(b["decisions"] for b in f["batches"]),
                "clips": sum("clipped" in b for b in f["batches"]),
                "packets": len(f["batches"]),
                "admissible_before_room": len(groups[n][0]),
                "symbols": len(periods[n]["spans"]),
            }
            for n, f in signals.items()
        },
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path,
                [
                    __file__,
                    d.__file__,
                    m.__file__,
                    r.__file__,
                    h.__file__,
                    r.cap.__file__,
                ],
            )
        },
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx34-*"))]
        },
        "risk": q["risk"],
        "costs": q["costs"],
        "versions": q["versions"],
        "vectorbt": record["version"],
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "training_eligible": False,
        "production_eligible": False,
    }
    obj = json.loads(gzip.decompress(c.pack(obj)))
    out = ROOT / "summary.json"
    if out.exists():
        before = json.loads(out.read_text())
        assert all(
            before[k] == v for k, v in obj.items() if k not in ("code", "created_utc")
        )
    else:
        out.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")


def strip_benchmark(packets, tradable):
    """Discard every BTC review before eligibility checks and random pairing."""
    assert d.REFERENCE not in tradable
    for item in packets.values():
        assert item["symbols"] == [d.REFERENCE, *tradable]
        item["symbols"] = list(tradable)
        for b in item["batches"]:
            n = len(tradable) - len(b["missing"]) + 1
            clocks, extra = divmod(b["decisions"], n)
            assert extra == 0
            b["reference_decisions"] = clocks
            b["decisions"] -= clocks
            b["reference_rows"] = sum(row["symbol"] == d.REFERENCE for row in b["rows"])
            b["rows"] = [row for row in b["rows"] if row["symbol"] != d.REFERENCE]
            assert all(row["symbol"] in tradable for row in b["rows"])
    return packets


def run(feed=None, reference=None):
    cfg = d.config()
    build, desk, paper = o.load_adapter()
    if feed is None:
        feed = d.Feed(d.periods(desk, cfg))
        with ThreadPoolExecutor(3) as pool:
            result = list(pool.map(feed.collect, ("hours", "fees", "months")))
        assert all(a == b for a, b in result), feed.failures
    markets, inputs = d.build(feed)
    for n, q in feed.qs.items():
        assert (
            q["symbols"] == cfg["symbols"]
            and paper.MIN_STOP_FRACTION == q["minimum_stop"]
        )
        h.stamp(r.memory(desk, markets[n]), q)
    h.save(ROOT / "okx34-inputs.json.gz", inputs)
    if reference is None:
        reference = d.benchmark(feed)
    refinfo = {
        k: {
            "source": src,
            "sha256": hashlib.sha256(x.astype("<f8").tobytes()).hexdigest(),
            "count": len(x),
        }
        for (_, k), (x, src) in reference.items()
    }
    charts = deepcopy(feed.qs)
    for n, q in charts.items():
        markets[n].update(reference)
        q["symbols"] = [d.REFERENCE, *cfg["symbols"]]
        h.stamp(r.memory(desk, markets[n]), q)
    h.save(
        ROOT / "okx34-chart-reference.json.gz",
        {
            "benchmark": refinfo,
            "schedules": {n: q["schedule"] for n, q in charts.items()},
        },
    )
    path = ROOT / "okx34-signals.json.gz"
    if path.exists():
        packets = unpack(path.name)
    else:
        packets = strip_benchmark(h.scan(charts, markets, build, desk), cfg["symbols"])
        h.save(path, packets)
    for n, q in charts.items():
        assert [b["feed_sha"] for b in q["schedule"]] == [
            b["feed_sha"] for b in packets[n]["batches"]
        ]
        assert packets[n]["symbols"] == cfg["symbols"]
    data = m.prices(markets, feed.qs, packets)
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "settle"],
        input=c.pack(data),
        check=True,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        run()

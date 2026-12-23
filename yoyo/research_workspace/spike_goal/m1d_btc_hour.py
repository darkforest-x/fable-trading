"""One cross-market condition on the locked two-leg M1-D short, two years separately.

.venv/bin/python -m yoyo.research_workspace.spike_goal.m1d_btc_hour
The later year reuses the previous native receipts. Never trade the BTC reference.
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
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import m1d_btc_history as hist
from . import m1d_transfer as x

d, h, m, r, o, c = x.d, x.h, x.m, x.r, x.o, x.c
ROOT = x.ROOT.parent / "exp-spike-m1d-btc-hour-okx34-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_btc_hour"
ARMS = ("base", "m15_edge_reject", "btc_hour")
HOUR = 12 * o.FIVE
unpack = r.scoped(x.unpack, ROOT=ROOT)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    parent = d.config()
    assert cfg["parent_hash"] == o.sha(x.ROOT / "summary.json")
    assert cfg["source"] == o.sha(Path(x.__file__))
    assert cfg["dates_utc_exclusive"][-1] == parent["dates_utc_exclusive"][0]
    assert tuple(cfg["arms"]) == ARMS
    for field in ("symbols", "risk", "costs", "controls", "precision"):
        assert cfg[field] == parent[field]
    return cfg


def completed_hour(hourly, t):
    """Return the native OKX BTC H1 open and close for [floor(t)-1h, floor(t))."""
    last = t // HOUR * HOUR
    i = hourly[:, 0].searchsorted(last) - 1
    if i < 0 or hourly[i, 0] != last - HOUR:
        raise ValueError("Absent closed BTC hour")
    return [last - HOUR, last, float(hourly[i, 1]), float(hourly[i, 4])]


def feature_input(markets, periods, packets, year):
    """Use the identical hashed chart reference and lock features before allocation."""
    read = x.unpack if year == "inspected" else unpack
    bench = read("okx34-chart-reference.json.gz")["benchmark"]["1H"]
    clock = {}
    for n, packet in packets.items():
        a = markets[n][d.REFERENCE, "1H"][0]
        assert hashlib.sha256(a.astype("<f8").tobytes()).hexdigest() == bench["sha256"]
        feed, _ = x.precision(m.rule.parent.upper.quote.lb.executable)(packet)
        for row in m.rule.parent.sample("prior", feed["batches"], -1):
            if r.accepts(row):
                key = row["event"]
                assert key not in clock and row["symbol"] != d.REFERENCE
                clock[key] = [row["t"], *completed_hour(a, row["t"])]
    h.save(ROOT / f"okx34-{year}-hour.json.gz", {"reference": bench, "events": clock})
    return {"year": year, "prices": m.prices(markets, periods, packets)}


def apply_gate(edge, opening, closing):
    """Only an upper rejection with a strictly bearish BTC hour passes."""
    return (edge > 0) & (closing < opening)


def masks(values, times):
    assert values.keys() == times.keys()
    version, original = m.rule.vector_masks(values)
    data = [[int(ARMS[1] in v), *times[k][-2:]] for k, v in original.items()]
    script = """
import sys,json,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_btc_hour import apply_gate
x=np.asarray(json.load(sys.stdin),dtype=float)
gate=vbt.IndicatorFactory(input_names=['edge','op','cl'],output_names=['ok'])
v=gate.from_apply_func(apply_gate).run(*x.T).ok
print(json.dumps([vbt.__version__,v.to_numpy().reshape(-1).tolist()]))
"""
    output = subprocess.check_output(
        [str(Path.home() / ".local/bin/vectorbt-python"), "-c", script],
        input=json.dumps(data).encode(),
    )
    actual_version, ok = json.loads(output)
    assert actual_version == version
    assert ok == [apply_gate(*v) for v in data]
    for key, passes in zip(original, ok):
        original[key] = [tag for tag in ARMS[:2] if tag in original[key]]
        if passes:
            original[key].append(ARMS[-1])
    return version, original


def export(year, tag, record, groups, summary, times):
    with x.TemporaryDirectory() as tmp:
        r.scoped(x.report_csv, ROOT=Path(tmp))(tag, record, groups, summary)
        path = Path(tmp) / ("okx34-" + tag + ".csv")
        with path.open(encoding="utf-8-sig", newline="") as inp:
            rows = list(csv.reader(inp))
    rows[0] += ["BTC已收盘时间UTC", "BTC开盘", "BTC收盘", "BTC共振"]
    for row in rows[1:]:
        event = row[-1]
        _, _, end, op, cl = times[event]
        row[0] = "前一年复核" if year == "earlier" else "已查看年度"
        row.extend(
            [
                datetime.fromtimestamp(end / 1000, timezone.utc).isoformat(),
                op,
                cl,
                int(ARMS[2] in record["gates"][event]),
            ]
        )
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    path = ROOT / f"okx34-{year}-{tag}.csv"
    raw = buf.getvalue().encode("utf-8-sig")
    if path.exists():
        assert path.read_bytes() == raw
    else:
        path.write_bytes(raw)


def settle(payload):
    import nautilus_trader
    import pandas as pd

    cfg = config()
    year = payload["year"]
    assert year in ("earlier", "inspected")
    source = x.ROOT if year == "inspected" else ROOT
    read = r.scoped(x.unpack, ROOT=source)
    qs = read("okx34-inputs.json.gz")["periods"]
    packets = read("okx34-signals.json.gz")
    clock = unpack(f"okx34-{year}-hour.json.gz")["events"]
    frames, receipts = {}, {}
    for n, q in qs.items():
        assert q["versions"] == [
            platform.python_version(),
            np.__version__,
            pd.__version__,
            nautilus_trader.__version__,
        ]
        assert q["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP] == cfg["risk"]
        assert q["costs"] == [c.MAKER, c.TAKER, c.SLIP]
        feed, excluded = x.precision(m.rule.parent.upper.quote.lb.executable)(
            packets[n]
        )
        arrays = {s: np.asarray(a) for s, a in payload["prices"][n].items()}
        name = f"okx34-{n}-orders.json.gz"
        if (source / name).exists():
            receipt = read(name)
            book = receipt["book"]
            series, drift = h.actual_charges(q, book, arrays)
            assert not drift
            audit = h.exact_assessment(q, feed, book, arrays, series)
            assert receipt["reference"] == json.loads(gzip.decompress(c.pack(audit)))
        else:
            assert year == "earlier"
            book = x.ledger(q, feed, arrays)
            series, changes = h.actual_charges(q, book, arrays)
            ref = h.exact_assessment(q, feed, book, arrays, series)
            receipt = {
                "book": book,
                "excluded": excluded,
                "corrections": changes,
                "reference": ref,
            }
            h.save(ROOT / name, receipt)
        receipts[n] = receipt
        frames[n] = m.prepare_year(q, feed, book, arrays)
    rule = SimpleNamespace(
        vector_masks=lambda facts: masks(facts, clock), parent=m.rule.parent
    )
    summary, record, groups, _ = r.scoped(m.portfolio, rule=rule)(frames, ARMS)
    for n in frames:
        for group in h.GROUPS:
            prior = receipts[n]["reference"]["far_room"]["accounts"][group]
            cur = record["accounts"][n]["base"][group]
            assert cur["accepted"] == prior["accepted"]
            assert abs(cur["end"] - prior["end"]) < 1e-8
    if year == "inspected":
        original = json.loads((x.ROOT / "summary.json").read_text())["result"]
        for tag in ARMS[:2]:
            assert original[tag] == json.loads(gzip.decompress(c.pack(summary[tag])))
    h.save(ROOT / f"okx34-{year}-accounts.json.gz", record)
    for tag in ARMS:
        export(year, tag, record, groups, summary[tag], clock)
    report = {
        "result": summary,
        "exit_audit": x.details(summary, frames, receipts, record),
        "calendar": json.loads((source / "config.json").read_text())[
            "dates_utc_exclusive"
        ],
        "checks": {
            n: {
                "decisions": sum(b["decisions"] for b in f["batches"]),
                "clips": sum("clipped" in b for b in f["batches"]),
                "packets": len(f["batches"]),
                "before_room": len(groups[n][0]),
                "available": len(qs[n]["spans"]),
            }
            for n, f in packets.items()
        },
        "versions": q["versions"],
        "vectorbt": record["version"],
    }
    h.save(ROOT / f"okx34-{year}-result.json.gz", report)


def inspected(feed, reference):
    qs = x.unpack("okx34-inputs.json.gz")["periods"]
    packets = x.unpack("okx34-signals.json.gz")
    markets = {
        n: {
            **reference,
            **{
                (s, "5m"): (
                    feed.verified[s][0][
                        : feed.verified[s][0][:, 0].searchsorted(v["end"])
                    ],
                    None,
                )
                for s, v in q["spans"].items()
            },
        }
        for n, q in qs.items()
    }
    payload = feature_input(markets, qs, packets, "inspected")
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "settle"],
        input=c.pack(payload),
        check=True,
    )


def earlier(feed, reference, coverage):
    h.save(ROOT / "okx34-recovery.json.gz", coverage)
    bind = SimpleNamespace(**dict(vars(d), config=config))
    proxy = SimpleNamespace(prices=lambda *args: feature_input(*args, "earlier"))
    scan = r.scoped(x.run, ROOT=ROOT, d=bind, m=proxy, unpack=unpack, MODULE=MODULE)
    scan(feed, reference)


def save():
    cfg = config()
    results = {k: unpack(f"okx34-{k}-result.json.gz") for k in ("earlier", "inspected")}
    obj = {
        "years": results,
        "pass_both": all(v["result"]["btc_hour"]["pass"] for v in results.values()),
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx34-*"))]
        },
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path,
                [
                    __file__,
                    hist.__file__,
                    x.__file__,
                    d.__file__,
                    m.__file__,
                    h.__file__,
                    r.cap.__file__,
                ],
            )
        },
        "risk": cfg["risk"],
        "costs": cfg["costs"],
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "training_eligible": False,
        "production_eligible": False,
    }
    path = ROOT / "summary.json"
    if path.exists():
        before = json.loads(path.read_text())
        assert all(
            before[k] == v for k, v in obj.items() if k not in ("created_utc", "code")
        )
    else:
        path.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")


def run():
    cfg = config()
    desk = o.load_adapter()[1]
    later = d.Feed(d.periods(desk, d.config()))
    assert later.collect("months") == (len(later.months), len(later.months))
    d.verify_fives(later)
    inspected(later, d.benchmark(later))
    early = d.Feed(d.periods(desk, cfg))
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(early.collect, ("hours", "fees", "months")))
    coverage = hist.repair(early)
    earlier(early, hist.reference(early), coverage)
    save()


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        run()

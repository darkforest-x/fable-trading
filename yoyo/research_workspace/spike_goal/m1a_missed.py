"""One fixed comparison of the archived V3 native 15m and hourly M1-A detectors.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.m1a_missed OUTDIR CHARTDIR
The missing-hour partition and the historical chart labels are retrospective.
Neither may condition admission, prices, the two exits or control selection.
"""

from __future__ import annotations

import csv
import gzip
import json
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import numpy as np

from . import m1a_replay as replay
from .observe import FIVE, PERIODS, QUARTER, ROOT, sha

DIR = ROOT / "experiments/active"
PATHS = {
    "15m": (
        "chart-quarter",
        "chart-quarter",
        "0a66ba491f6ddf91de122c2879b3318109ac1742326fafea5ab2c004ae4b38ac",
        "00f02ed7eae61685088f56101e9bfbb355b9c45c7522a76a7eb9998687f0c7a7",
    ),
    "1h": (
        "m1-quarter",
        "quarter",
        "2f8864f2e7f93f412821296896b9127d2a08c782ce88abaf3a36f7615aefa075",
        "f268bd1249b2f7ce2a96833ac9b8fbd99c3cc526fd1ab93f303c069f47e801b4",
    ),
}
HOUR = 4 * QUARTER


def get(clock):
    name, tag, feed_sha, cap_sha = PATHS[clock]
    root = DIR / f"exp-spike-{name}-okx26-20261219-v1"

    def load(suffix, digest):
        p = root / f"okx26-{tag}{suffix}.json.gz"
        assert sha(p) == digest
        with gzip.open(p) as f:
            return json.load(f)

    feed, cap = load("", feed_sha), load("-capital", cap_sha)
    assert feed["sources"]["engines"]["PlaybookModelV3Engine"] == replay.V3
    assert feed["minimum_stop"] == 0.002 and cap["costs"] == [0.0002, 0.0005, 0.0005]
    assert cap["engine"]["versions"][-1] == "1.231.0"
    assert feed_sha in cap["engine"]["inputs"]
    for key, window in PERIODS.items():
        assert (
            tuple(feed["windows"][key])
            == tuple(cap["periods"][key]["window"])
            == window
        )
    return feed, cap


def calendar(feed):
    """Return the immutable common observation prefixes, including missing instruments."""
    return [
        (
            b["period"],
            b["week"],
            b["start"],
            b["cutoff"],
            b["expires"],
            b["missing"],
            b["feed_sha"],
        )
        for b in feed["batches"]
        if b["period"] in PERIODS
    ]


def events(feed, model="M1-A"):
    seen = set()
    for b in feed["batches"]:
        if b["period"] not in PERIODS:
            continue
        for r in b["rows"]:
            if (
                r["arm"] != "V3"
                or r["model"] != model
                or r.get("skip") == "outside_period"
            ):
                continue
            assert (
                r["event"] not in seen
                and r["symbol"] not in b["missing"]
                and r["side"] == 1
            )
            assert (
                r["week"] == b["week"]
                and r["origin"] < r["msb"] <= r["plan_time"] < r["t"] <= b["cutoff"]
            )
            seen.add(r["event"])
            yield dict(
                r, period=b["period"], week_start=b["start"], week_end=b["expires"]
            )


def sweep(r):
    """Match the actual extreme, not merely two different sweeps in the same week."""
    return (r["symbol"], r["week"], r["origin"] // HOUR, r["stop"])


def partition(q, h, c):
    index = {sweep(r): r for r in h}
    assert len(index) == len(h) and len({sweep(r) for r in q}) == len(q)
    other = {sweep(r) for r in c}
    weeks = {k[:2] for k in index}
    for r in q:
        hit = index.get(sweep(r))
        if hit:
            assert r["mid"] == hit["mid"] and r["target"] == hit["target"]
        r.update(
            missed=hit is None,
            week_missed=sweep(r)[:2] not in weeks,
            hour_c=sweep(r) in other,
            hour_event=hit["event"] if hit else "",
            hour_time=hit["t"] if hit else None,
            hour_filled=bool(hit and "levels" in hit),
        )


def economics(t):
    """Convert the exact original half-leg R receipts to percentages of starting notional."""
    assert t["side"] == 1 and len(t["legs"]) == 2 and t["risk"] > 0
    scale = 100 * t["risk"] / t["price"]
    v = {
        k: sum(x[k] for x in t["legs"]) / 2
        for k in ("gross", "fees", "friction", "funding", "net")
    }
    assert abs(v["net"] - t["net_r"]) < 1e-10
    assert abs(v["gross"] - v["fees"] - v["friction"] - v["funding"] - v["net"]) < 1e-8
    for l in t["legs"]:
        assert t["time"] <= l["exit_time"] <= t["time"] + FIVE * (t["end_i"] - t["i"])
        fee = (
            t["price"] * 0.0005
            + l["exit_price"] * (0.0002 if l["reason"] == 4 else 0.0005)
        ) / t["risk"]
        assert abs(fee - l["fees"]) < 1e-5
    return dict(
        **{k + "_pct": x * scale for k, x in v.items()},
        net_r=v["net"],
        win=int(v["net"] > 0),
        ambiguous=int(any(x["ambiguous"] for x in t["legs"])),
        legs_at_expiry=sum(x["reason"] == 0 for x in t["legs"]),
        first_paid=int(
            any(x["key"].endswith("/0") and x["reason"] == 4 for x in t["legs"])
        ),
        final_paid=int(
            any(x["key"].endswith("/1") and x["reason"] == 4 for x in t["legs"])
        ),
    )


def attach(rows, cap):
    tickets = defaultdict(list)
    alt = {}
    for period in PERIODS:
        receipt = cap["periods"][period]
        for t in receipt["tickets"]:
            if t["event"].startswith("V3/") and t["model"] == "M1-A":
                tickets[t["event"]].append(t)
        for t in receipt["alternative"]:
            alt[(t["event"], t["draw"])] = t
    assert set(tickets) == {r["event"] for r in rows if "levels" in r}
    for r in rows:
        if "levels" not in r:
            continue
        ts = sorted(tickets[r["event"]], key=lambda t: t["draw"])
        actual = ts[0]
        assert [t["draw"] for t in ts] == list(range(actual["matches"] + 1))
        assert (
            actual["price"] == r["entry"]
            and actual["time"] == r["entry_time"] == r["t"] + FIVE
        )
        data = []
        for t in ts:
            assert (
                t["symbol"] == r["symbol"]
                and (t["end_i"] - t["i"]) * FIVE == r["expires"] - r["entry_time"]
            )
            if t["draw"]:
                assert (
                    r["expires"] - r["entry_time"]
                    < abs(t["time"] - r["entry_time"])
                    <= 30 * replay.DAY
                )
            precision = cap["periods"][r["period"]]["instruments"][t["symbol"]][
                "digits"
            ]
            assert [t["stop"]] + t["targets"] == [
                round(v * t["price"] / r["entry"], precision) for v in r["levels"]
            ]
            obs = economics(t)
            other = alt.get((t["event"], t["draw"]))
            assert bool(obs["ambiguous"]) == bool(other)
            obs.update(
                worst_path_r=min(t["net_r"], other["net_r"]) if other else t["net_r"]
            )
            data.append(obs)
        r.update(
            data[0],
            matches=len(ts) - 1,
            controls=[t["time"] for t in ts[1:]],
            control={k: sum(d[k] for d in data[1:]) / (len(ts) - 1) for k in data[0]}
            if len(ts) > 1
            else {},
            exits=[
                (l["exit_time"], l["exit_price"], l["reason"]) for l in actual["legs"]
            ],
        )


def returns(rows):
    if not rows:
        return {"n": 0}
    keys = (
        "win",
        "gross_pct",
        "fees_pct",
        "friction_pct",
        "funding_pct",
        "net_pct",
        "net_r",
        "first_paid",
        "final_paid",
        "worst_path_r",
    )
    result = {k: float(np.mean([r[k] for r in rows])) for k in keys}
    result.update(
        n=len(rows),
        wins=sum(r["win"] for r in rows),
        total_r=sum(r["net_r"] for r in rows),
        loss_tail_pct=min(r["net_pct"] for r in rows),
        median_pct=float(np.median([r["net_pct"] for r in rows])),
        ambiguous=sum(r["ambiguous"] for r in rows),
        expiry_legs=sum(r["legs_at_expiry"] for r in rows),
    )
    return result


def ci(rows):
    """Resample complete NY weeks across symbols. Pair before clustering."""
    if not rows:
        return {}
    week = defaultdict(lambda: np.zeros(4))
    for r in rows:
        week[r["week"]] += np.array(
            [
                1,
                r["net_pct"],
                r["net_pct"] - r["control"]["net_pct"],
                r["net_r"] - r["control"]["net_r"],
            ]
        )
    arr = np.array(list(week.values()))
    rng = np.random.default_rng(20261223)
    total = arr[rng.integers(len(arr), size=(10000, len(arr)))].sum(axis=1)
    low, high = np.percentile(total[:, 1:] / total[:, :1], [2.5, 97.5], axis=0)
    return dict(
        weeks=len(week),
        **{
            k: [lo, hi]
            for k, lo, hi in zip(["net_pct", "delta_pct", "delta_r"], low, high)
        },
    )


def stats(rows):
    trades = [r for r in rows if "net_r" in r]
    matched = [r for r in trades if r["matches"]]
    return {
        "signals": len(rows),
        "symbol_weeks": len({sweep(r)[:2] for r in rows}),
        "skip": dict(Counter(r["skip"] for r in rows if "skip" in r)),
        "actual": returns(trades),
        "paired": returns(matched),
        "random": returns([r["control"] for r in matched]),
        "ci95": ci(matched),
        "n_draws": sum(r["matches"] for r in trades),
    }


def study():
    a, ac = get("15m")
    b, bc = get("1h")
    assert a["symbols"] == b["symbols"] and a["symbols"][0] == "BTC-USDT-SWAP"
    assert calendar(a) == calendar(b) and ac["risk"] == bc["risk"]
    for period in PERIODS:
        hashes = [
            {
                s: v["ohlc_sha256"]
                for s, v in book["periods"][period]["instruments"].items()
            }
            for book in (ac, bc)
        ]
        assert hashes[0] == hashes[1]
    q, h = list(events(a)), list(events(b))
    assert not any(r["symbol"] == a["symbols"][0] for r in q + h)
    partition(q, h, list(events(b, "M1-C")))
    attach(q, ac)
    attach(h, bc)
    keys = {sweep(r) for r in q}
    missing = Counter(s for row in calendar(a) for s in row[5])
    summary = {
        "inputs": PATHS,
        "symbols": a["symbols"][1:],
        "windows": PERIODS,
        "skipped_symbol_batches": missing,
        "feed_batches": len(calendar(a)),
        "version": ac["engine"]["versions"],
    }
    summary["groups"] = {}
    for label, subset in [
        ("all", q),
        ("hour", h),
        ("hour_only", [r for r in h if sweep(r) not in keys]),
        ("both", [r for r in q if not r["missed"]]),
        ("miss", [r for r in q if r["missed"]]),
        ("week_miss", [r for r in q if r["week_missed"]]),
        ("hour_c", [r for r in q if r["missed"] and r["hour_c"]]),
        ("no_hour_long", [r for r in q if r["missed"] and not r["hour_c"]]),
        ("eth_miss", [r for r in q if r["symbol"] == "ETH-USDT-SWAP" and r["missed"]]),
    ]:
        summary["groups"][label] = {
            "full": stats(subset),
            **{
                name: stats([r for r in subset if r["period"] == name])
                for name in PERIODS
            },
        }
    return q, h, summary


def qualifies(price, peak):
    return Decimal(str(peak)) > Decimal("1.03") * Decimal(str(price))


def write_rows(file, rows):
    with file.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for r in rows for k in r))
        )
        writer.writeheader()
        writer.writerows(rows)


def charts(q, folder, exe, checkpoint):
    from .m1a_chart_export import render_case

    folder.mkdir(parents=True, exist_ok=True)
    client = replay.audit.base.History()
    grouped = defaultdict(list)
    for r in q:
        grouped[sweep(r)[:2]].append(r)
    local = {s: replay.local_bars(s) for s in sorted({s for s, w in grouped})}

    def work(events):
        symbol = events[0]["symbol"]
        labels, bars, source, attempts = replay.recover(
            exe, client, local[symbol], events
        )
        for r, d in zip(events, labels):
            coin = symbol.split("-")[0]
            d.update(
                symbol=coin,
                week=r["week"],
                event=r["event"],
                missed=r["missed"],
                week_missed=r["week_missed"],
                net_pct=r.get("net_pct"),
                original_ms=r["t"],
                original_price=r["reference"],
                source=source,
                checks=attempts,
                updated=d["signal_ms"] != r["plan_time"] + QUARTER,
                image="",
            )
            if qualifies(d["signal_price"], d["peak"]):
                tag = "H1miss" if r["missed"] else "Both"
                name = f"{tag}_{r['week']}_{coin}_{r['origin']}_TP{d['tp_pct']:.3f}.png"
                d["image"] = name

        return labels, bars

    output = []
    if checkpoint.exists():
        for line in checkpoint.read_text().splitlines():
            prev = json.loads(line)
            key = (prev[0]["symbol"] + "-USDT-SWAP", prev[0]["week"])
            assert [r["event"] for r in grouped[key]] == [r["event"] for r in prev]
            if all(not r["image"] or (folder / r["image"]).is_file() for r in prev):
                output.extend(prev)
                del grouped[key]
    # Recent public-history weeks first, including weeks no longer in the local store.
    jobs = sorted(grouped.values(), key=lambda group: -group[0]["week_start"])
    with (
        ProcessPoolExecutor(max_workers=3) as charts_pool,
        ThreadPoolExecutor(max_workers=5) as pool,
    ):
        queue = {pool.submit(work, batch): batch for batch in jobs}
        renders = []
        failed = []
        for i, future in enumerate(as_completed(queue), 1):
            try:
                items, bars = future.result()
            except (
                RuntimeError,
                ValueError,
                AssertionError,
                subprocess.CalledProcessError,
            ) as exc:
                print("Failed", queue[future][0]["event"], str(exc), flush=True)
                failed.append(str(exc))
                continue
            output.extend(items)
            for info in items:
                if info["image"]:
                    renders.append(
                        charts_pool.submit(
                            render_case, info, bars, folder / info["image"]
                        )
                    )
            if i % 30 == 0 or i == len(jobs):
                print(
                    "Chart weeks",
                    i,
                    len(jobs),
                    "signals",
                    len(output),
                    "images",
                    len(renders),
                    flush=True,
                )
        for task in renders:
            task.result()
        if failed:
            saved = defaultdict(list)
            for item in output:
                saved[item["symbol"], item["week"]].append(item)
            checkpoint.write_text(
                "".join(json.dumps(items) + "\n" for items in saved.values())
            )
            raise RuntimeError(failed[:5])
    output.sort(key=lambda x: (x["week"], x["symbol"], x["sweep_ms"]))
    images = [r for r in output if r["image"]]
    assert len({r["event"] for r in output}) == len(output) == len(q)
    assert len(images) == len({r["image"] for r in images})
    assert {r["image"] for r in images} == {p.name for p in folder.glob("*.png")}
    return output


def main(out, folder):
    out.mkdir(parents=True, exist_ok=True)
    q, h, summary = study()
    print("Signals / matched inputs verified", len(q), len(h), flush=True)
    write_rows(
        out / "events.csv",
        [
            dict(clock=clock, **r)
            for clock, rows in [("15m", q), ("1h", h)]
            for r in rows
        ],
    )
    (out / "accounting.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
    )
    with tempfile.TemporaryDirectory() as d:
        exe = replay.compile_chart(d)
        labels = charts(q, folder, exe, out / ".labels-checkpoint.jsonl")
    (out / "accounting.json").unlink()
    (out / ".labels-checkpoint.jsonl").unlink(missing_ok=True)
    write_rows(out / "charts.csv", labels)
    photos = [r for r in labels if r["image"]]
    write_rows(folder / "index.csv", photos)
    summary["chart"] = {
        "all": len(labels),
        "updated": sum(r["updated"] for r in labels),
        "images": len(photos),
        "missed": sum(r["missed"] for r in photos),
        "week_missed": sum(r["week_missed"] for r in photos),
        "eligible": sum(r["net_pct"] is not None for r in photos),
        "net_above_three": sum((r["net_pct"] or 0) > 3 for r in photos),
        "losses": sum((r["net_pct"] or 0) < 0 for r in photos),
        "source": Counter(r["source"] for r in labels),
    }
    summary.update(
        created=datetime.now(timezone.utc).isoformat(),
        code=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        files={name: sha(out / name) for name in ["events.csv", "charts.csv"]},
    )
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
    )
    print(summary["chart"])


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))

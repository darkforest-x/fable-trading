"""Execute one M1-B decision at the later of the two native observations.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.m1b_confirm
The earlier event is historical evidence of the same sweep, not an order.
Rejoin the two source books, then use only the native ticket with exactly
the requested decision time, entry time, expiry, barriers and costs.
"""

from __future__ import annotations

import csv
import gzip
import json
import platform
import subprocess
from collections import Counter
from datetime import datetime, timezone
from statistics import median

from . import m1_family_receipts as family
from . import m1a_missed as prior
from . import radar
from .m1a_check import local, pct
from .observe import FIVE, PERIODS, QUARTER, sha

DIR = prior.DIR / "exp-spike-m1b-confirm-okx26-20261223-v1"
NAMES = {"late": "1H晚确认", "same": "同时确认", "early": "1H先确认"}


def source(config):
    parent = prior.DIR / config["parent"]
    manifest = parent / "summary.json"
    assert sha(manifest) == config["manifest_sha256"]
    meta = json.loads(manifest.read_text())
    assert all(sha(parent / f) == h for f, h in meta["files"].items())
    q, h, original = family.study()
    for key in ("windows", "inputs", "costs", "minimum_stop", "skipped_symbol_batches"):
        assert original[key] == meta[key]
    with gzip.open(parent / "receipts.json.gz") as stream:
        index = {(r["clock"], r["event"]): r for r in json.load(stream)}
    # Limit the join to first-visible geometry; no historical TP or revised wick.
    for r in q + h:
        ref = index.pop((r["clock"], r["event"]))
        for name in (
            "t",
            "msb",
            "stop",
            "plan_time",
            "score",
            "reference",
            "entry",
            "net_r",
        ):
            assert ref.get(name) == r.get(name)
        for name in ("mon_high", "mon_low", "sweep_price", "edge_ms"):
            r[name] = ref[name]
        if r["clock"] == "15m":
            for name in ("first_retest_ms", "first_retest_price"):
                r[name] = ref[name]
    assert not index
    return q, h, original


def triple(r):
    """Use the wick observed by the initial 15m plan, after the MSB close."""
    assert r["clock"] == "15m" and r["side"] == -1 and r["model"] == "M1-B"
    assert (
        r["edge_ms"]
        < r["origin"]
        < r["msb"]
        <= r["first_retest_ms"]
        <= r["plan_time"]
        < r["t"]
    )
    return r["mon_high"] <= r["first_retest_price"] < r["sweep_price"]


def clock(q, h):
    """The 1H observation only has to match the subtype and sweep."""
    assert q["clock"] == "15m" and h["clock"] == "1h"
    assert q["model"] == h["model"] == "M1-B" and q["side"] == h["side"] == -1
    assert prior.sweep(q) == prior.sweep(h)
    for k in (
        "period",
        "sweep_price",
        "mon_high",
        "mon_low",
        "mid",
        "target",
        "expires",
    ):
        assert q[k] == h[k], k
    if h["t"] > q["t"]:
        return "late", h
    return ("early" if h["t"] < q["t"] else "same"), q


def verify_order(r, decision, minimum):
    """Revalidate admission at the later close and first subsequent 5m quote."""
    assert r["t"] == decision
    why = radar.reason(r, minimum)
    if not why:
        assert r["entry_time"] == decision + FIVE < r["expires"]
        levels = radar.levels(r, r["entry"], minimum)
        if levels is None:
            why = "next_quote/insufficient_room"
        else:
            assert levels == r["levels"] == [r["stop"], r["mid"], r["target"]]
            assert all(r["entry_time"] <= x[0] <= r["expires"] for x in r["exits"])
    assert r.get("skip") == why
    assert ("net_r" in r) == ("levels" in r) == (why is None)


def pairs(q, h, minimum):
    b = [r for r in h if r["model"] == "M1-B"]
    by_sweep = {prior.sweep(r): r for r in b}
    assert len(b) == len(by_sweep)
    out = []
    for a in q:
        if a["model"] != "M1-B" or not triple(a):
            continue
        other = by_sweep.get(prior.sweep(a))
        assert a["missed"] == (other is None)
        if other is None:
            continue
        assert other["event"] == a["other_event"] and a["event"] == other["other_event"]
        kind, order = clock(a, other)
        for r in (a, other):
            assert r["plan_time"] + QUARTER == r["t"]
            assert r["sweep_price"] * 1.0015 == r["stop"]
        verify_order(order, max(a["t"], other["t"]), minimum)
        if kind == "same":
            assert a.get("entry") == other.get("entry") and a.get("exits") == other.get(
                "exits"
            )
        out.append((a, other, kind, order))
    assert len(out) == len({prior.sweep(a) for a, *_ in out})
    return sorted(out, key=lambda pair: (pair[3]["t"], pair[0]["symbol"]))


def summarize(rows):
    baseline = [a for a, *_ in rows]
    orders = [r for *_, r in rows]
    common = [(a, r) for a, _, _, r in rows if "net_r" in a and "net_r" in r]
    wait = [(r["t"] - a["t"]) // 60000 for a, _, _, r in rows]
    # The early baseline is conditional on eventual confirmation. Never send
    # its trade or control into the later-clock P&L.
    return {
        "confirmed": prior.stats(orders),
        "wait_minutes": [min(wait), median(wait), max(wait)],
        "earlier_retrospective": prior.stats(baseline),
        "common_early": prior.stats([a for a, _ in common]),
        "common_wait": prior.stats([r for _, r in common]),
        "paired_timing_ci": prior.ci([dict(r, control=a) for a, r in common]),
    }


def detail(pair):
    q, h, kind, r = pair
    fill = "net_r" in r
    return {
        "合约": q["symbol"],
        "纽约周一": q["week"],
        "确认顺序": NAMES[kind],
        "15m首次确认（北京时间）": local(q["t"]),
        "1H首次确认（北京时间）": local(h["t"]),
        "等待分钟": (r["t"] - q["t"]) // 60000,
        "双确认（北京时间）": local(r["t"]),
        "模拟成交（北京时间）": local(r["entry_time"]) if fill else "",
        "双确认收盘价": r["close"],
        "实际模拟成交价": r["entry"] if fill else "",
        "未成交原因": r.get("skip", ""),
        "周一高": q["mon_high"],
        "扫高": q["sweep_price"],
        "首次回抽高": q["first_retest_price"],
        "止损": r["stop"],
        "第一目标": r["mid"],
        "第二目标": r["target"],
        "毛收益": pct(r.get("gross_pct")),
        "手续费": pct(r.get("fees_pct")),
        "滑点": pct(r.get("friction_pct")),
        "资金费成本": pct(r.get("funding_pct")),
        "净收益": pct(r.get("net_pct")),
        "净R": r.get("net_r", ""),
        "配对随机净收益": pct(r.get("control", {}).get("net_pct")),
        "对照用原15m入场净收益（事后分组）": pct(q.get("net_pct")),
        "15m事件": q["event"],
        "1H事件": h["event"],
        "采用周期": r["clock"],
    }


def run():
    config = json.loads((DIR / "config.json").read_text())
    q, h, meta = source(config)
    rows = pairs(q, h, meta["minimum_stop"])
    counts = Counter(k for _, _, k, _ in rows)
    assert counts == {"late": 36, "early": 3, "same": 28}
    groups = {}
    for name in ("all", *NAMES, "not_late"):
        part = [
            pair
            for pair in rows
            if name == "all"
            or pair[2] == name
            or (name == "not_late" and pair[2] != "late")
        ]
        groups[name] = {
            period: summarize(
                [
                    pair
                    for pair in part
                    if period == "full" or pair[0]["period"] == period
                ]
            )
            for period in ("full", *PERIODS)
        }
        if name in ("all", "late"):
            with (DIR / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(
                    f, fieldnames=list(detail(part[0])), lineterminator="\n"
                )
                writer.writeheader()
                writer.writerows(map(detail, part))
    audit = [
        {"quarter": a["event"], "hourly": b["event"], "timing": kind, "order": r}
        for a, b, kind, r in rows
    ]
    raw = json.dumps(
        audit, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()
    (DIR / "orders.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    result = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "sources": meta,
        "counts": counts,
        "groups": groups,
        "files": {
            name: sha(DIR / name)
            for name in ("config.json", "all.csv", "late.csv", "orders.json.gz")
        },
        "training_eligible": False,
        "production_eligible": False,
    }
    (DIR / "summary.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    print(counts)


if __name__ == "__main__":
    run()

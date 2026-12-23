"""Single-name dependence with no rank substitution or new entry logic.

Rebuild only the capital paths from unchanged NautilusTrader receipts. Preserve
empty and inactive names so that the number of informative deletions is clear.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import m1d_roster_transfer as g

e, w, h, r, o = g.e, g.w, g.h, g.r, g.o
c, rule = e.c, e.m.rule
ROOT = g.ROOT.parent / "exp-spike-m1d-leave-one-out-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_leave_one_out"


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    parent = g.config()
    assert cfg["parent"] == g.ROOT.name and cfg["summary"] == o.sha(
        g.ROOT / "summary.json"
    )
    for k in (
        "risk",
        "costs",
        "controls",
        "fixed",
        "gate",
        "dates_utc_exclusive",
        "symbols",
    ):
        assert cfg[k] == parent[k]
    assert tuple(cfg["arms"]) == e.q.ARMS
    assert len(roster(cfg)) == len(set(roster(cfg))) == 60
    return cfg


def roster(cfg):
    return sorted(cfg["symbols"]["old"] + cfg["symbols"]["other"])


def pairs():
    result = {"early_" + k: v for k, v in e.u.earlier().items()}
    result.update(e.q.earlier())
    result.update(e.a.existing())
    return result


def prepare(cache, doc, cuts):
    assert w.checks(cache) == doc["windows"]
    frames, curves, index = {}, {}, {}
    for i, (n, pair) in enumerate(pairs().items()):
        assert all(v[0]["window"] == cuts[i : i + 2] for v in pair)
        market = e.q.market if i < 4 else rule.market
        frame = w.combine(*(e.z.frame(item, cache, market) for item in pair))
        curves[n] = e.z.reconcile(n, frame, doc["record"])
        frames[n] = frame
        for row in frame[0][0]:
            assert row["event"] not in index
            index[row["event"]] = row
    assert len(frames) == len(cuts) - 1 == 9
    return frames, curves, index


def without(orders, omitted, frame, old, curve):
    """Omit before admission to allow a previously skipped event to fill."""
    kept = [t for t in orders if t["symbol"] != omitted]
    if len(kept) == len(orders):
        return old, curve
    _, prices, grid, _ = frame
    ledger = c.allocate(kept, prices, grid, sample_at=slice(None))
    marks = ledger.pop("sampled_equity")
    assert marks[288] == c.CAPITAL
    return ledger, (grid, marks)


def calculate(tag, name, books, frames, curves, index, record):
    full, last, changes = {}, {}, {}
    for group in h.GROUPS:
        parts, nav, delta = [], [], {}
        for n, frame in frames.items():
            old = record["accounts"][n][tag][group]
            paid, marks = without(
                books[n][group], name, frame, old, curves[n][tag][group]
            )
            if paid is not old:
                before = {a["event"] for a in old["accepted"]}
                after = {a["event"] for a in paid["accepted"]}
                assert all(index[k]["symbol"] != name for k in after)
                delta[n] = {
                    "added": sorted(after - before),
                    "lost": sorted(before - after),
                    "paid": paid,
                }
            parts.append(paid)
            nav.append(marks)
        arm = rule.aggregate(parts, nav, index)
        arm.update(h.rolling(arm["monthly"]))
        full[group] = arm
        last[group] = rule.aggregate(parts[-1:], nav[-1:], index)
        changes[group] = delta
    return {"full": full, "latest": last, "changed_accounts": changes}


def summarize(result):
    x = result["all"]
    return {
        "trades": x["trades"],
        "wins": x["win"],
        "win_rate": x["win_rate"],
        "gross": x["components"].get("gross", 0.0),
        "net": x["net"],
        "max_dd": x["max_dd"],
        "min_half": min(x["half_net"]),
        "matched": result["matched"]["net"],
        "random1": result["random1"]["net"],
        "random2": result["random2"]["net"],
        "vs_mean": result["matched"]["net"]
        - (result["random1"]["net"] + result["random2"]["net"]) / 2,
        "skips": x["skips"],
    }


def analyze(tag, frames, curves, index, record, symbols, parent):
    books, counts = {}, {}
    for n, frame in frames.items():
        selected = [t for t in frame[0][1] if tag in record["gates"][t["event"]]]
        books[n] = dict(rule.parent.chain.cc.groups(selected))
        for ticket in books[n]["all"]:
            s = ticket["symbol"]
            assert s in symbols and index[ticket["event"]]["symbol"] == s
            counts[s] = counts.get(s, 0) + 1
    assert sum(counts.values()) == parent["total"][tag]["signals"]
    baseline = calculate(tag, None, books, frames, curves, index, record)
    for group in h.GROUPS:
        assert baseline["full"][group] == parent["total"][tag][group]
        half = parent["periods"]["primary"][tag][group]
        assert all(half[k] == v for k, v in baseline["latest"][group].items())
    details, entries = {"intact": baseline}, []
    for symbol in ["intact", *symbols]:
        if symbol in counts:
            details[symbol] = calculate(
                tag, symbol, books, frames, curves, index, record
            )
        case = details.get(symbol, baseline)
        for period in ("full", "latest"):
            entries.append(
                dict(
                    arm=tag,
                    omitted=symbol,
                    period=period,
                    removed_signals_54m=counts.get(symbol, 0),
                    **summarize(case[period]),
                )
            )
    return details, entries


def save_csv(rows):
    fp = io.StringIO()
    writer = csv.DictWriter(fp, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    src = ROOT / "okx60-deletions.csv"
    data = fp.getvalue().encode("utf-8-sig")
    if src.exists():
        assert src.read_bytes() == data
    else:
        src.write_bytes(data)


def settle(payload):
    import nautilus_trader
    import pandas as pd

    cfg = config()
    parent = json.loads((g.ROOT / "summary.json").read_text())
    assert parent["versions"] == [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    doc = w.feed.archived(g.ROOT, "okx60-accounts.json.gz")
    cache = {(s, i, j): (src, np.asarray(data)) for s, i, j, src, data in payload}
    frames, curves, index = prepare(
        cache, doc, list(map(o.millis, cfg["dates_utc_exclusive"]))
    )
    all_rows, active = [], {}
    for arm in cfg["arms"]:
        detail, rows = analyze(
            arm, frames, curves, index, doc["record"], roster(cfg), parent
        )
        h.save(ROOT / ("okx60-" + arm + ".json.gz"), detail)
        active[arm] = len(detail) - 1
        all_rows.extend(rows)
    assert len(all_rows) == 244
    save_csv(all_rows)
    out = {
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "parent": cfg["summary"],
        "versions": parent["versions"],
        "sources": {**parent["sources"], Path(__file__).name: o.sha(Path(__file__))},
        "marks": len(cache),
        "reconciled_accounts": len(frames) * len(e.q.ARMS) * len(h.GROUPS),
        "names_with_signals": active,
        "results": all_rows,
        "training_eligible": False,
        "production_eligible": False,
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx60-*"))]
        },
    }
    dst = ROOT / "summary.json"
    out = json.loads(gzip.decompress(c.pack(out)))
    if dst.exists():
        saved = json.loads(dst.read_text())
        assert all(
            saved[k] == v for k, v in out.items() if k not in ("code", "created_utc")
        )
    else:
        dst.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def pay(cache):
    r.scoped(e.z.pay, MODULE=MODULE)(cache)


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pay(w.feed.fetch_slices(pairs(), w.d.audit.base.History()))

"""One additional closed-clock gate on the original M1-D room selection.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.m1d_clock_check.
Never expose the earlier replication to the selector. Native orders are shared
with the parent and all interval gates consume only the last completed bar.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import inspect
import io
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np

from . import m1d_prior_year as h
from . import m1d_rewind as replay

o, c, rule = h.o, h.c, h.rule
ROOT = replay.ctx.p.ROOT / "exp-spike-m1d-clock-check-okx26-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_clock_check"
OLD = (*h.KEYS, "prior", "winter", "summer", "preceding", "primary")
NEW = ("older_a", "older_b")
KEYS = ("base", "m5_bear", "h1_bear", "h4_bear", "m5_h1_bear", "m15_edge_reject")


def config():
    conf = json.loads((ROOT / "config.json").read_text())
    assert tuple(conf["arms"]) == KEYS and set(KEYS) <= set(rule.RULES)
    assert conf["parent_module"] == o.sha(Path(h.__file__))
    assert conf["parent_hash"] == o.sha(h.ROOT / "summary.json")
    assert conf["selection_hash"] == o.sha(rule.ROOT / "selection.json")
    return conf


def prior(stem):
    source = h.ROOT / ("okx26-prior-year-" + stem + ".json.gz")
    manifest = json.loads((h.ROOT / "summary.json").read_text())
    return replay.ctx.p.archive(source, manifest["files"][source.name])


def periods(fw):
    old = prior("inputs")["periods"]["first"]
    proxy = SimpleNamespace(source=lambda: old)
    return replay.scoped(h.frames, data=proxy)(fw, config())


def attach(qs, raw):
    """Check one print per eight-hour slot. Keep the true times for all costs."""
    next_rates = prior("inputs")["periods"]["first"]["funding"]
    step = h.funding.f.EIGHT
    for q in reversed(list(qs.values())):
        q["funding"] = {}
        for s, span in q["spans"].items():
            slots = {}
            for t, v in raw[s].items():
                left = t - t % step
                if span["left"] <= left <= span["end"]:
                    assert left not in slots and np.isfinite(v)
                    slots[left] = [t, v]
            assert sorted(slots) == list(range(span["left"], span["end"] + step, step))
            times = [slots[k] for k in sorted(slots)]
            assert times[-1] == next_rates[s]["prints"][0]
            q["funding"][s] = {
                "ticks": [[k, slots[k][1]] for k in sorted(slots)],
                "prints": times,
            }
        next_rates = q["funding"]


def choose(summary):
    """Rank eligible gates on seven already viewed halves, preferring breadth."""
    baseline = summary["base"]["all"]["trades"]

    def allowed(k):
        z = summary[k]
        a = z["all"]
        return (
            a["trades"] * 2 >= baseline
            and a["win"] * 100 > 65 * a["trades"]
            and a["net"] > 0
            and a["max_dd"] <= 0.35
            and z["matched"]["end"] > (z["random1"]["end"] + z["random2"]["end"]) / 2
        )

    def rank(k):
        a = summary[k]["all"]
        return sum(x > 0 for x in a["half_net"]), min(a["half_net"]), a["net"]

    return max([k for k in KEYS if allowed(k)], key=rank, default=None)


def features(group, bars, sparse=False):
    rows, ts = group
    orders = {t["event"]: t for t in ts if not t["draw"]}
    result = {}
    for r in rows:
        if not replay.accepts(r):
            continue
        key = r["event"]
        s, lft, end = rule.window(orders[key])
        if sparse:
            x = bars[s, lft, end][1]
        else:
            a = bars[s]
            i, j = a[:, 0].searchsorted([lft, end])
            x = a[i:j]
        result[key] = rule.features(r, x)
    return result


def prepare_year(q, feed, book, arrays):
    rows = rule.parent.sample("prior", feed["batches"], -1)
    group = (rows, book["tickets"])
    left, right = book["window"]
    grid = np.arange(left - 288 * o.FIVE, right + o.FIVE, o.FIVE)
    marks = {}
    for s, x in arrays.items():
        assert (
            hashlib.sha256(x.astype("<f8").tobytes()).hexdigest()
            == q["bars"][s]["ohlc_sha256"]
        )
        offset = (q["spans"][s]["left"] - left) // o.FIVE
        assert np.array_equal(x[:, 0] + o.FIVE, grid[offset:])
        _, _, rate = h.cash_marks(q["funding"][s]["prints"], grid[offset:], x[:, 4])
        marks[s] = (
            np.pad(x[:, 4], (offset, 0), constant_values=np.nan),
            np.pad(rate, (offset, 0)),
        )
    return group, marks, grid, features(group, arrays)


def earlier_inputs(obj):
    old = h.config()
    books, groups = h.old(old)
    rates = rule.funding()
    rates["prior"] = h.data.source()["funding"]
    sparse = {(s, lft, u): ("previous", np.asarray(x)) for s, lft, u, x in obj["marks"]}
    packets = prior("signals")
    periods0 = prior("inputs")["periods"]
    orders = prior("orders")
    frames = {}
    for k in h.KEYS:
        feed, _ = rule.parent.upper.quote.lb.executable(packets[k])
        arrays = {s: np.asarray(x) for s, x in obj["prices"][k].items()}
        frames[k] = prepare_year(periods0[k], feed, orders[k]["book"], arrays)
    for name, g in groups.items():
        market, grid = rule.market(books[name], g[1], rates[name], sparse)
        frames[name] = g, market, grid, features(g, sparse, True)
    return frames


def portfolio(frames, arms):
    facts = {k: v for _, _, _, part in frames.values() for k, v in part.items()}
    assert len(facts) == sum(len(f[3]) for f in frames.values())
    version, gates = rule.vector_masks(facts)
    groups = {}
    accounts, curves = {}, {}
    for n, (g, mkt, grid, _) in frames.items():
        groups[n] = g
        accounts[n], curves[n] = {}, {}
        for arm in arms:
            ts = [t for t in g[1] if arm in gates.get(t["event"], [])]
            records, nav = {}, {}
            for key, items in rule.parent.chain.cc.groups(ts):
                rec = c.allocate(items, mkt, grid, sample_at=slice(None))
                nav[key] = grid, rec.pop("sampled_equity")
                records[key] = rec
                if key == "all":
                    records["independent"] = [
                        {f: t[f] for f in ("event", "matches", "net_r")} for t in items
                    ]
            accounts[n][arm] = records
            curves[n][arm] = nav
    summarize = replay.scoped(h.summarize, ARMS=arms)
    stats = summarize(tuple(frames), groups, accounts, curves)
    return (
        stats,
        {"accounts": accounts, "gates": gates, "facts": facts, "version": version},
        groups,
        curves,
    )


def select(obj):
    frames = earlier_inputs(obj)
    assert tuple(frames) == OLD
    summary, record, _, _ = portfolio(frames, KEYS)
    old = json.loads((h.ROOT / "summary.json").read_text())["all"]["far_room"]
    for key in h.GROUPS:
        a = summary["base"][key]
        b = old[key]
        assert (a["win"], a["trades"]) == (b["win"], b["trades"])
        assert max(abs(a[f] - b[f]) for f in ("end", "max_dd")) < 1e-8
    winner = choose(summary)
    assert winner is not None
    lock = {
        "selected": winner,
        "config": o.sha(ROOT / "config.json"),
        "selector_sha256": hashlib.sha256(
            inspect.getsource(choose).encode()
        ).hexdigest(),
        "stats": summary,
    }
    path = ROOT / "selection.json"
    h.save(ROOT / "okx26-clock-selection.json.gz", record)
    text = (
        json.dumps(json.loads(gzip.decompress(c.pack(lock))), indent=2, allow_nan=False)
        + "\n"
    )
    if path.exists():
        assert path.read_text() == text
    else:
        path.write_text(text)
    print("Frozen clock gate", winner, flush=True)
    return winner, frames


def combine(old, new, winner):
    arms = tuple(dict.fromkeys(("base", winner)))
    frames = {**new, **old}
    assert tuple(frames) == (*NEW, *OLD)
    total, record, groups, curves = portfolio(frames, arms)
    summarize = replay.scoped(h.summarize, ARMS=arms)
    test = summarize(NEW, groups, record["accounts"], curves)
    h.save(ROOT / "okx26-clock-accounts.json.gz", record)
    for arm in arms:
        subset = {
            n: {"far_room": block[arm]} for n, block in record["accounts"].items()
        }

        def keep(r, kind=arm):
            return kind in record["gates"].get(r["event"], [])

        export = replay.scoped(h.export, replay=SimpleNamespace(accepts=keep))
        path = ROOT / ("okx26-" + arm + ".csv")
        with TemporaryDirectory() as tmp:
            raw = Path(tmp) / "export.csv"
            export(raw, tuple(frames), groups, subset, total[arm]["all"])
            with raw.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
        assert rows[0][12] == "报价UTC"
        out = io.StringIO()
        for row in rows[1:]:
            row[0] = "新增复核" if row[12][:10] < "2023-06-01" else "七段比较"
        csv.writer(out).writerows(rows)
        data = out.getvalue().encode("utf-8-sig")
        if path.exists():
            assert path.read_bytes() == data
        else:
            path.write_bytes(data)
    return total, test


def settle(obj):
    import nautilus_trader
    import pandas as pd

    conf = config()
    winner, old = select(obj["selection"])
    periods0 = json.loads(
        gzip.decompress((ROOT / "okx26-clock-inputs.json.gz").read_bytes())
    )["periods"]
    packets = json.loads(
        gzip.decompress((ROOT / "okx26-clock-signals.json.gz").read_bytes())
    )
    fresh, receipts = {}, {}
    path = ROOT / "okx26-clock-orders.json.gz"
    known = json.loads(gzip.decompress(path.read_bytes())) if path.exists() else None
    for n, k in zip(NEW, h.KEYS):
        q = periods0[k]
        assert q["versions"] == [
            platform.python_version(),
            np.__version__,
            pd.__version__,
            nautilus_trader.__version__,
        ]
        assert q["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP] == conf["risk"]
        assert q["costs"] == [c.MAKER, c.TAKER, c.SLIP]
        feed, removed = rule.parent.upper.quote.lb.executable(packets[k])
        arrays = {s: np.asarray(x) for s, x in obj["prices"][k].items()}
        if known is None:
            book = replay.ledger(q, feed, arrays)
            series, corrections = h.actual_charges(q, book, arrays)
        else:
            book = known[n]["book"]
            corrections = known[n]["corrections"]
            series, changes = h.actual_charges(q, book, arrays)
            assert not changes
        ref = h.exact_assessment(q, feed, book, arrays, series)
        receipts[n] = {
            "book": book,
            "excluded": removed,
            "corrections": corrections,
            "reference": ref,
        }
        fresh[n] = prepare_year(q, feed, book, arrays)
    h.save(path, receipts)
    total, validation = combine(old, fresh, winner)
    result = {
        "selected": winner,
        "replication": validation,
        "all": total,
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "costs": q["costs"],
        "risk": q["risk"],
        "versions": q["versions"],
        "sources": {
            p.name: o.sha(p)
            for p in map(Path, [__file__, h.__file__, replay.__file__, rule.__file__])
        },
        "inputs": [
            conf["parent_hash"],
            conf["selection_hash"],
            rule.parent.PAID,
            rule.parent.FEED,
        ],
        "checks": {
            n: {
                "decisions": sum(b["decisions"] for b in f["batches"]),
                "clips": sum("clipped" in b for b in f["batches"]),
                "packets": len(f["batches"]),
            }
            for n, f in packets.items()
        },
        "files": {
            p.name: o.sha(p)
            for p in [
                ROOT / "config.json",
                ROOT / "selection.json",
                *sorted(ROOT.glob("okx26-*")),
            ]
        },
        "production_eligible": False,
        "training_eligible": False,
    }
    final = ROOT / "summary.json"
    info = json.loads(gzip.decompress(c.pack(result)))
    if final.exists():
        prev = json.loads(final.read_text())
        assert all(
            prev[k] == v for k, v in info.items() if k not in ("code", "created_utc")
        )
    else:
        final.write_text(json.dumps(info, indent=2, allow_nan=False) + "\n")
    print("Validated", winner, validation[winner]["pass"], flush=True)


def prices(markets, periods0, packets):
    result = {}
    for n, feed in packets.items():
        result[n] = {}
        for s in sorted(
            {r["symbol"] for r in rule.parent.sample("prior", feed["batches"], -1)}
        ):
            x = markets[n][s, "5m"][0]
            result[n][s] = x[
                x[:, 0] >= periods0[n]["spans"][s]["left"] - 289 * o.FIVE, :5
            ].tolist()
    return result


def study_inputs(latest=None, previous=None, history=None):
    conf = h.config()
    periods0 = prior("inputs")["periods"]
    if history is None:
        history = h.load(periods0)
    markets = h.provenance(periods0, history)
    return {
        "marks": h.slices(*h.old(conf), latest, previous),
        "prices": prices(markets, periods0, prior("signals")),
    }


def launch(cmd, payload):
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, cmd],
        input=c.pack(payload),
        check=True,
    )


def run(study=None, cache=None, rates=None):
    if study is None:
        study = study_inputs()
    launch("select", study)
    build, desk, paper = o.load_adapter()
    fresh = periods(desk)
    if rates is None:
        hashes = replay.scoped(h.costs, attach_rates=attach)(fresh)
    else:
        raw, hashes = rates
        attach(fresh, raw)
    if cache is None:
        cache = h.load(fresh)
    markets = h.provenance(fresh, cache)
    for k, q in fresh.items():
        assert paper.MIN_STOP_FRACTION == q["minimum_stop"]
        h.stamp(replay.memory(desk, markets[k]), q)
    h.save(ROOT / "okx26-clock-inputs.json.gz", {"periods": fresh, "archives": hashes})
    signals = ROOT / "okx26-clock-signals.json.gz"
    if signals.exists():
        packets = json.loads(gzip.decompress(signals.read_bytes()))
    else:
        packets = h.scan(fresh, markets, build, desk)
        h.save(signals, packets)
    launch("settle", {"selection": study, "prices": prices(markets, fresh, packets)})


if __name__ == "__main__":
    if sys.argv[1:] == ["select"]:
        select(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    elif sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        run()

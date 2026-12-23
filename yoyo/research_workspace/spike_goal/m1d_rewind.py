"""Backward replication of the locked M1-D rule with exact archived Swift packets.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.m1d_rewind.
OHLC stays in memory. Use native engines and a temporary directory for the
standalone Swift binary and native order receipts. No changes to the live desk.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import m1d_confluence as rule
from . import m1d_rewind_data as data
from . import mac_backward_context as ctx
from . import mac_upper_recovery as signal
from . import observe as o

ROOT = ctx.p.ROOT / "exp-spike-m1d-rewind-okx26-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_rewind"
c = rule.c
cap = rule.parent.chain.cap
scoped = signal.m.scoped


def config():
    conf = json.loads((ROOT / "config.json").read_text())
    path = rule.ROOT / "selection.json"
    assert (
        o.sha(path) == conf["selection_sha256"]
        and o.sha(Path(rule.__file__)) == conf["rules_sha256"]
    )
    assert conf["rule"] == json.loads(path.read_text())["selected"] == "far_room"
    assert o.sha(rule.ROOT / "summary.json") == conf["previous_summary_sha256"]
    original = rule.parent.p.archive(
        rule.parent.BASE / "okx26-mac-upper-recovery.json.gz", rule.parent.FEED
    )
    return conf, original


def memory(fw, cache):
    """Bind the original desk Prefix to an exact, gap-checked in-memory slice."""

    def read(db, s, k, step, left, right):
        assert db == s and step == data.STEPS[k]
        x = cache[s, k][0]
        i, j = x[:, 0].searchsorted([left, right])
        view = x[i:j]
        assert np.array_equal(view[:, 0], np.arange(left, right, step))
        return [(int(t), *vals) for t, *vals in view.tolist()]

    def connect(runtime, s):
        return nullcontext(s)

    class InMemory(fw.Prefix):
        pass

    InMemory.__init__ = scoped(fw.Prefix.__init__, connect=connect, _read=read)
    return SimpleNamespace(
        Prefix=InMemory, week_window=fw.week_window, connect=connect, _read=read
    )


def calendar():
    source = ctx.p.archive(ctx.SOURCE, ctx.SHA)
    return [
        {k: v for k, v in b.items() if k in ctx.half.META} for b in source["batches"]
    ]


def check_packets(fw, symbols, jobs):
    """Verify original byte identity including volume, clock alignment and warmups."""

    def verify(b):
        for field, key in (("cutoff", "feed_sha"), ("prefix_check", "clip_sha")):
            if not b.get(field):
                continue
            buf, _, _ = signal.radar.payload(fw, symbols, b, b[field])
            if b["monday"]:
                buf = signal.low.mac.s.mon.strip_prices(buf)
            assert hashlib.sha256(buf).hexdigest() == b[key], (
                b["week"],
                b["monday"],
                field,
            )
        return 1

    return sum(map(verify, jobs))


def verify_reference(fw):
    """Independently recover the original H4 desk quotes from the same M5 data."""
    from . import mac_backward_receipts as reference

    old = ctx.p.archive(ctx.SOURCE, ctx.SHA)
    desk = SimpleNamespace(**dict(vars(o), load_adapter=lambda: (None, fw, None)))
    packets = scoped(reference.four_rows, o=desk)(old)
    read = scoped(reference.additional, desk_quotes=lambda: packets)
    extra = {k: {"batches": []} for k in ("fixed", "two", "half", "hour", "five")}
    four = next(rows for k, rows, _ in read(old, extra) if k == "four")
    assert four and all(r["arm"] != "V3" for r in four)
    assert all("entry" not in r for b in old["batches"] for r in b["four"])
    return len(four)


def observe(q, cache):
    conf, archive = config()
    build, desk, paper = o.load_adapter()
    fw = memory(desk, cache)
    jobs = calendar()
    verified = verify_reference(fw)
    assert len(jobs) == len(q["schedule"])
    assert paper.MIN_STOP_FRACTION == q["minimum_stop"] == archive["minimum_stop"]
    assert archive["symbols"] == q["symbols"] and q["risk"] == conf["risk"]
    for b, w in zip(jobs, q["schedule"]):
        assert all(b[k] == v for k, v in w.items())
    feed = {k: q[k] for k in ("symbols", "first", "minimum_stop", "windows")}
    feed.update(
        batches=[],
        reference_quotes=verified,
        native=archive["native"],
        inputs=[data.native.SHA, ctx.SHA, rule.parent.FEED, conf["selection_sha256"]],
    )
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        bridge = folder / "main.swift"
        bridge.write_text(signal.source())
        assert o.sha(bridge) == archive["native"]["bridge"]
        exe = signal.radar.compile_native(
            build, folder, depth=True, bridge=bridge, transform=signal.mirror
        )
        assert o.sha(folder / "Source.swift") == archive["native"]["generated"]
        signal.low.packets.fixed.run(jobs, feed, exe, fw, fn=signal.collect)
    for b, w in zip(feed["batches"], jobs):
        assert b["feed_sha"] == w["feed_sha"]
        b.update(w)
    signal.radar.decisions(feed["batches"], fw, q["minimum_stop"], q["windows"])
    return feed


def ledger(q, feed, arrays):
    """Bind the existing capital.period and fills functions to frozen OHLC in RAM."""
    import pandas as pd

    def bars(s, left, end):
        x = arrays[s]
        assert q["spans"][s]["left"] == left
        assert np.array_equal(x[:, 0], np.arange(left - 289 * o.FIVE, end, o.FIVE))
        digest = hashlib.sha256(x.astype("<f8").tobytes()).hexdigest()
        assert digest == q["bars"][s]["ohlc_sha256"]
        return pd.DataFrame(
            x[:, 1:],
            index=pd.to_datetime(x[:, 0].astype("int64") + o.FIVE, unit="ms", utc=True),
            columns=["open", "high", "low", "close"],
        ), digest

    mem = SimpleNamespace(**dict(vars(c), bars=bars))

    def serial(max_workers):
        return ThreadPoolExecutor(max_workers=1)

    fills = scoped(cap.fills, c=mem)
    period = scoped(cap.period, c=mem, ProcessPoolExecutor=serial, fills=fills)
    with tempfile.TemporaryDirectory() as tmp:
        engine = {k: q[k] for k in ("versions", "risk", "costs")}
        book, _ = period(
            "prior",
            feed,
            q["funding"],
            Path(tmp),
            engine,
            arms=(),
            reuse=None,
            partial=False,
            windows=q["windows"],
            tradables=feed["symbols"],
            binary_btc=True,
            previous_non_btc=None,
        )
    return book


def assess(q, feed, book, arrays):
    rows = rule.parent.sample("prior", feed["batches"], -1)
    start, end = q["windows"]["prior"]
    tickets = book["tickets"]
    actual = {v["event"]: v for v in tickets if v["draw"] == 0}
    assert set(actual) == {r["event"] for r in rows}
    for r in rows:
        rule.parent.upper.verify(r, start, end, q["minimum_stop"])
    keep = {r["event"] for r in rows if accepts(r)}
    grid = np.arange(start - 288 * o.FIVE, end + o.FIVE, o.FIVE)
    market = {}
    for s in book["instruments"]:
        x = arrays[s]
        offset = (q["spans"][s]["left"] - start) // o.FIVE
        assert np.array_equal(grid[offset:], x[:, 0] + o.FIVE)
        rate = cap.e.rates_for(q["funding"][s]["ticks"], grid[offset:])
        market[s] = (
            np.pad(x[:, 4], (offset, 0), constant_values=np.nan),
            np.pad(rate, (offset, 0)),
        )
    results = {}
    alt = {cap.key(t): t for t in book["alternative"]}
    original_config = json.loads((rule.ROOT / "config.json").read_text())
    for key, ids in (("base", set(actual)), ("far_room", keep)):
        items = [t for t in tickets if t["event"] in ids]
        accounts = cap.evaluate(items, alt, market, grid)
        paid = [t for t in items if t["draw"] == 0]
        detail = dict(accounts, independent=paid)
        stats = rule.interval(
            [detail],
            {r["event"]: r for r in rows},
            {cap.key(t): t for t in items},
            original_config,
        )
        results[key] = dict(
            accounts=accounts,
            signals=len(ids),
            independent_wins=sum(t["net_r"] > 0 for t in paid),
            admitted_pass=passes(accounts),
            **stats,
        )
    return results


def accepts(r):
    """Apply only the previously locked gate, with no dependence on the next quote."""
    return r["close"] - r["low"] >= r["stop"] - r["close"]


def passes(accounts):
    a = accounts["all"]
    return bool(
        a["trades"] >= 8
        and a["win"] * 100 > 65 * a["trades"]
        and a["end"] > c.CAPITAL
        and a["max_dd"] <= 0.35
        and accounts["matched"]["end"]
        > (accounts["random1"]["end"] + accounts["random2"]["end"]) / 2
    )


def stability(earlier, historical):
    """The validation and prior calendar each start flat. Keep development separate."""
    output = {}
    for key, trial in earlier.items():
        full = historical["combined"][key]
        late = historical["validation"][key]
        accounts = {}
        for group, first in trial["accounts"].items():
            months = full[group]["monthly"]
            values = list(months.values())
            rolling = [sum(values[j : j + 6]) for j in range(len(values) - 5)]
            later = late[group]
            assert len(months) == 24
            assert abs(sum(values) - full[group]["net"]) < 1e-6
            accounts[group] = {
                "prior_and_validation_wins": first["win"] + later["win"],
                "prior_and_validation_n": first["trades"] + later["trades"],
                "prior_end": first["end"],
                "validation_end": later["end"],
                "historical_rolling_six_positive": sum(x > 0 for x in rolling),
                "historical_rolling_six_count": len(rolling),
                "historical_rolling_six_min_usdt": min(rolling),
                "historical_positive_months": sum(x > 0 for x in values),
                "historical_loss_months": sum(x < 0 for x in values),
                "historical_flat_months": sum(x == 0 for x in values),
                "historical_latest_four_months_usdt": sum(values[-4:]),
                "validation_largest_symbol_net": max(later["symbol_net"].values()),
                "validation_largest_week_net": max(later["weekly_net"].values()),
                "five_half_years_end": first["end"] * full[group]["end"] / c.CAPITAL,
                "five_half_years_wins": first["win"] + full[group]["win"],
                "five_half_years_n": first["trades"] + full[group]["trades"],
            }
        output[key] = accounts
    return output


def settle(payload):
    import platform

    import nautilus_trader
    import pandas as pd

    config()
    q = data.source()
    assert [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ] == q["versions"]
    assert q["costs"] == [c.MAKER, c.TAKER, c.SLIP] and q["risk"] == [
        c.CAPITAL,
        c.SLOTS,
        c.RISK,
        c.CAP,
    ]
    frozen = ctx.p.archive(
        rule.parent.BASE / "okx26-mac-upper-recovery-capital.json.gz", rule.parent.PAID
    )
    for src in (
        Path(c.__file__),
        Path(cap.__file__),
        o.ROOT / "yoyo/layers/l3_backtest/nautilus_independent.py",
    ):
        assert o.sha(src) == frozen["engine"]["sources"][src.name]
    obj = json.loads(gzip.decompress(payload))
    feed, excluded = rule.parent.upper.quote.lb.executable(obj["feed"])
    arrays = {s: np.asarray(x) for s, x in obj.pop("prices").items()}
    book = ledger(q, feed, arrays)
    results = assess(q, feed, book, arrays)
    obj.update(excluded=excluded, book=book, results=results)
    receipt = ROOT / "okx26-m1d-rewind.json.gz"
    packed = c.pack(obj)
    if receipt.exists():
        assert json.loads(gzip.decompress(receipt.read_bytes())) == json.loads(
            gzip.decompress(packed)
        )
    else:
        receipt.write_bytes(packed)
    summary = {
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "files": {f.name: o.sha(f) for f in (ROOT / "config.json", receipt)},
        "sources": {
            f.name: o.sha(f)
            for f in [Path(__file__), Path(data.__file__), Path(rule.__file__)]
        },
        "inputs": feed["inputs"],
        "windows": q["windows"],
        "costs": q["costs"],
        "risk": q["risk"],
        "versions": q["versions"],
        "symbols": len(q["spans"]),
        "packets": len(feed["batches"]),
        "reference_quotes": feed["reference_quotes"],
        "clips": sum("clipped" in b for b in feed["batches"]),
        "decisions": sum(b["decisions"] for b in feed["batches"]),
        "results": results,
        "stability": stability(
            results, json.loads((rule.ROOT / "summary.json").read_text())
        ),
        "training_eligible": False,
        "production_eligible": False,
    }
    path = ROOT / "summary.json"
    if not path.exists():
        path.write_text(
            json.dumps(
                json.loads(gzip.decompress(c.pack(summary))), indent=2, allow_nan=False
            )
            + "\n"
        )
    print(
        {
            k: (v["signals"], v["accounts"]["all"]["win"], v["accounts"]["all"]["end"])
            for k, v in results.items()
        }
    )


def normalized(cache):
    result = {}
    for key, (x, src) in cache.items():
        if str(src).startswith("data/"):
            x = x.copy()
            adjusted = x[:, 5].round(6)
            assert np.max(abs(x[:, 5] - adjusted)) < 1e-8
            x[:, 5] = adjusted
        result[key] = (x, src)
    return result


def run(cache=None):
    q = data.source()
    if cache is None:
        cache = {}
        data.load(q, cache)
    assert set(cache) == {(s, k) for s in q["spans"] for k in data.STEPS}
    for (s, k), (x, _) in cache.items():
        data.validate(q, s, k, x)
    provenance = {s: {k: cache[s, k][1] for k in data.STEPS} for s in q["spans"]}
    # Local archives aggregate decimal contract volumes using floating sums.
    # Remove sub-nanocontract representation noise only. Full packet hashes
    # independently prove exact agreement with the original exchange series.
    cache = normalized(cache)
    feed = observe(q, cache)
    tradable = {r["symbol"] for r in rule.parent.sample("prior", feed["batches"], -1)}
    prices = {}
    for s in sorted(tradable):
        x = cache[s, "5m"][0]
        prices[s] = x[x[:, 0] >= q["spans"][s]["left"] - 289 * o.FIVE, :5].tolist()
    payload = c.pack({"prices": prices, "feed": feed, "provenance": provenance})
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "settle"],
        input=payload,
        check=True,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(sys.stdin.buffer.read())
    else:
        run()

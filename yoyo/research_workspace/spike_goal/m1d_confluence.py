"""Closed-bar confluence for the archived research-only M1-D upper recovery.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.m1d_confluence.
The isolated VectorBT process sees only pre-entry observation columns. Native
NautilusTrader receipts are immutable. Only admissions and sizing can change.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import capital as c
from . import mac_recovery_sides as parent
from . import observe as o

ROOT = parent.p.ROOT / "exp-spike-m1d-confluence-okx26-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_confluence"
RULES = (
    "base",
    "m5_bear",
    "h1_bear",
    "h4_bear",
    "m5_h1_bear",
    "h1_lower_close",
    "h4_lower_close",
    "h1_inside",
    "m15_edge_reject",
    "sweep_extension",
    "far_room",
)
HOUR = 12 * o.FIVE
TAIL = "recent"


def inputs(config):
    assert config["feed"] == parent.FEED and config["receipts"] == parent.PAID
    feed = parent.p.archive(
        parent.BASE / "okx26-mac-upper-recovery.json.gz", parent.FEED
    )
    data = parent.p.archive(
        parent.BASE / "okx26-mac-upper-recovery-capital.json.gz", parent.PAID
    )
    assert parent.FEED in data["inputs"] and tuple(config["arms"]) == RULES
    assert data["costs"] == [c.MAKER, c.TAKER, c.SLIP] == [0.0002, 0.0005, 0.0005]
    assert (
        data["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP] == [1000.0, 2, 0.01, 0.75]
    )
    groups = {}
    seen = set()
    for name in config["development"] + config["validation"] + [TAIL]:
        start, end = feed["windows"][name]
        book = data["recovery"][name]
        assert [start, end] == book["window"]
        rows = parent.sample(name, feed["batches"], -1)
        if name == TAIL:
            rows = [r for r in rows if r["t"] >= feed["windows"]["primary"][1]]
        ids = {r["event"] for r in rows}
        assert len(ids) == len(rows) and ids.isdisjoint(seen)
        seen.update(ids)
        tickets = [t for t in book["tickets"] if t["event"] in ids]
        actual = {t["event"]: t for t in tickets if not t["draw"]}
        assert set(actual) == ids and len(actual) == sum(
            t["draw"] == 0 for t in tickets
        )
        for r in rows:
            parent.upper.verify(r, start, end, feed["minimum_stop"])
            t = actual[r["event"]]
            assert (r["entry_time"], r["entry"], r["symbol"]) == (
                t["time"],
                t["price"],
                t["symbol"],
            )
        groups[name] = (rows, tickets)
    return data, groups


def window(t):
    left = t["time"] - o.FIVE
    if not t["draw"]:
        left = (left // (4 * HOUR) - 2) * 4 * HOUR
    return t["symbol"], left, t["time"] + (t["last"] - t["i"]) * o.FIVE


def features(r, bars):
    """M5 OHLC, last two fully closed UTC hours and 4h bars, known at t.
    Use the last M15 high, native box and sweep, stop and far objective at t.
    Nothing at the delayed quote t+5m, including that candle's open, is used.
    """
    t = r["t"]
    prefix = bars[bars[:, 0] < t]
    a = (t // (4 * HOUR) - 2) * 4 * HOUR
    assert np.array_equal(prefix[:, 0], np.arange(a, t, o.FIVE))
    assert prefix[-1, 4] == r["close"]

    def closed(width):
        j = (t // width * width - a) // o.FIVE
        k = width // o.FIVE
        return prefix[j - k, 1], prefix[j - 1, 4], prefix[j - k - 1, 4]

    op1, cl1, prev1 = closed(HOUR)
    op4, cl4, prev4 = closed(4 * HOUR)
    return [
        float(v)
        for v in (
            prefix[-1, 1],
            r["close"],
            op1,
            cl1,
            prev1,
            op4,
            cl4,
            prev4,
            r["high"],
            prefix[-3:, 2].max(),
            r["extreme"],
            r["line"],
            r["low"],
            r["stop"],
        )
    ]


def condition(*args):
    """A single categorical gate, evaluated by VectorBT on causal event columns."""
    m, c0, a, b, p, d, e, q, h, mh, x, line, low, stop, idx = args
    return (
        c0 > 0,
        c0 < m,
        b < a,
        e < d,
        (c0 < m) & (b < a),
        b < p,
        e < q,
        b <= h,
        (mh >= h) & (c0 < h),
        x > line,
        (c0 - low) >= (stop - c0),
    )[idx]


def vector_masks(features_by_event):
    code = """
import sys,json,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_confluence import RULES,condition
x=np.asarray(json.load(sys.stdin),dtype=float)
columns=['f'+str(i) for i in range(x.shape[1])]
factory=vbt.IndicatorFactory(input_names=columns,param_names=['rule'],output_names=['passed'])
gates=factory.from_apply_func(condition).run(*x.T,list(range(len(RULES)))).passed
print(json.dumps([vbt.__version__,gates.to_numpy().tolist()]))
"""
    out = subprocess.check_output(
        [str(Path.home() / ".local/bin/vectorbt-python"), "-c", code],
        input=json.dumps(list(features_by_event.values())).encode(),
    )
    version, values = json.loads(out)
    assert len(values) == len(features_by_event)
    gates = {}
    for (event, features0), row in zip(features_by_event.items(), values):
        assert row == [condition(*features0, i) for i in range(len(RULES))]
        gates[event] = [rule for rule, ok in zip(RULES, row) if ok]
    return version, gates


def funding():
    chain, p = parent.chain, parent.p
    early, src = chain.early, chain.d
    rc = src.rc
    old = p.archive(early.EARLY / "okx26-early-rates.json.gz", early.RATES)["funding"]
    late = {
        **c.read(p.BASE, "funding")["data"],
        **p.archive(rc.r.LEDGER / "okx26-funding.json.gz", rc.e.FUNDING_HASH)["added"],
    }
    recent = p.archive(rc.w.BASE / "okx26-recent.json.gz", rc.uc.FEED)
    recent["funding"].update(p.archive(rc.WIDE, rc.EXTRA)["added_funding"])
    btc = p.archive(src.mk.BASE / "okx26-chart-btc.json.gz", src.bc.FEED)["funding"]
    late["BTC-USDT-SWAP"] = btc["earlier"]
    recent["funding"]["BTC-USDT-SWAP"] = btc["rolling"]
    return {
        "winter": old,
        "summer": old,
        "preceding": late,
        "primary": late,
        "recent": recent["funding"],
    }


def market(book, tickets, rates, cache):
    """Only prices inside archived holding intervals can ever enter the ledger."""
    start, end = book["window"]
    grid = np.arange(start - 288 * o.FIVE, end + o.FIVE, o.FIVE)
    marks = {}
    for t in tickets:
        s, i, j = t["symbol"], t["i"], t["last"]
        if s not in marks:
            offset = (book["instruments"][s]["start"] - start) // o.FIVE
            taxes = parent.chain.d.rc.e.rates_for(rates[s]["ticks"], grid[offset:])
            marks[s] = np.full(len(grid), np.nan), np.pad(taxes, (offset, 0))
        prices, rate = marks[s]
        a = cache[window(t)][1]
        values = a[-(j - i + 1) :]
        assert np.array_equal(values[:, 0] + o.FIVE, grid[i : j + 1])
        assert grid[i] == t["time"] and values[0, 4] == t["price"]
        prior = prices[i : j + 1]
        assert (np.isnan(prior) | (prior == values[:, 4])).all()
        prices[i : j + 1] = values[:, 4]
        assert np.isfinite(prices[i : j + 1]).all()
        for leg in t["legs"]:
            z = grid.searchsorted(leg["exit_time"], side="right")
            assert i < z <= leg["j"] + 1 and grid[leg["j"]] <= end
            charge = t["side"] * np.dot(prices[i + 1 : z], rate[i + 1 : z]) / t["risk"]
            assert abs(leg["funding"] - charge) < 1e-9
            assert (
                abs(leg["gross"] - leg["fees"] - leg["friction"] - charge - leg["net"])
                < 1e-7
            )
        assert t["net_r"] == sum(v["net"] for v in t["legs"]) / 2
    return marks, grid


def qualify(row):
    account = row["all"]
    return (
        account["trades"] >= 20
        and account["win"] * 100 > 65 * account["trades"]
        and account["max_dd"] <= 0.35
        and min(account["counts"]) >= 8
        and min(account["half_net"]) > 0
        and row["matched"]["end"] > (row["random1"]["end"] + row["random2"]["end"]) / 2
    )


def choose(dev):
    candidates = [k for k in RULES[1:] if qualify(dev[k])]
    return max(
        candidates,
        key=lambda k: (min(dev[k]["all"]["half_net"]), dev[k]["all"]["end"]),
        default=None,
    )


def aggregate(parts, frames, rows):
    """Compound only flat boundaries. Native position sizing is homogeneous in equity."""
    import pandas as pd

    factor = 1.0
    amounts = Counter()
    values, stamps, accepted, gains, counts = [], [], [], [], []
    for rec, (grid, curve) in zip(parts, frames):
        if stamps:
            assert stamps[-1][-1] == grid[288]
        values.append(factor * curve[288:])
        stamps.append(grid[288:])
        gains.append(rec["end"] - c.CAPITAL)
        counts.append(rec["trades"])
        for a in rec["accepted"]:
            accepted.append((a["event"], factor * a["net"]))
        for k, v in rec["components"].items():
            amounts[k] += v * factor
        factor *= rec["end"] / c.CAPITAL
    nav = np.concatenate(values)
    times = np.concatenate(stamps)
    dd, peak, trough = c.drawdown(nav)
    assert abs(nav[-1] - c.CAPITAL - sum(v for _, v in accepted)) < 1e-6
    assert abs(nav[-1] - c.CAPITAL - amounts["net"]) < 1e-6
    # Assign the final closing mark of a month to the month it closes.
    ids = pd.to_datetime(times[1:] - 1, unit="ms", utc=True)
    month = ids.year * 12 + ids.month
    ends = np.r_[np.flatnonzero(month[:-1] != month[1:]) + 1, len(times) - 1]
    levels = np.r_[c.CAPITAL, nav[ends]]
    monthly = {str(ids[i - 1])[:7]: float(g) for i, g in zip(ends, np.diff(levels))}
    win = sum(v > 0 for _, v in accepted)
    by_week, by_symbol = Counter(), Counter()
    for key, v in accepted:
        by_week[rows[key]["week"]] += v
        by_symbol[rows[key]["symbol"]] += v
    return {
        "trades": len(accepted),
        "win": win,
        "win_rate": win / len(accepted) if accepted else None,
        "end": float(nav[-1]),
        "net": float(nav[-1] - c.CAPITAL),
        "max_dd": dd,
        "peak": int(times[peak]),
        "trough": int(times[trough]),
        "components": dict(amounts),
        "counts": counts,
        "half_net": gains,
        "monthly": monthly,
        "weekly_net": dict(by_week),
        "symbol_net": dict(by_symbol),
        "max_exposure": max(v["maximum_exposure"] for v in parts),
        "skips": sum(len(v["skips"]) for v in parts),
    }


def interval(parts, rows, tickets, config):
    """Resample whole NY signal weeks, without changing the admissions or refitting."""
    events = [v["event"] for r in parts for v in r["all"]["accepted"]]
    paired = [v["event"] for r in parts for v in r["independent"] if v["matches"] == 2]

    def boot(ids, fn):
        if not ids:
            return None
        weeks = sorted({rows[i]["week"] for i in ids})
        table = np.array(
            [
                [
                    sum(fn(i) for i in ids if rows[i]["week"] == w),
                    sum(rows[i]["week"] == w for i in ids),
                ]
                for w in weeks
            ]
        )
        rng = np.random.default_rng(config["seed"])
        summed = table[
            rng.integers(len(weeks), size=(config["bootstrap_draws"], len(weeks)))
        ].sum(axis=1)
        return {
            "n": len(ids),
            "weeks": len(weeks),
            "mean": float(table[:, 0].sum() / len(ids)),
            "ci95": np.quantile(summed[:, 0] / summed[:, 1], [0.025, 0.975]).tolist(),
        }

    def net(i, d=0):
        return tickets[i, d]["net_r"]

    return {
        "funded_win": boot(events, lambda i: int(net(i) > 0)),
        "funded_net_r": boot(events, net),
        "paired_delta_r": boot(paired, lambda i: net(i) - (net(i, 1) + net(i, 2)) / 2),
    }


def evaluate(name, group, data, rates, cache):
    rows, tickets = group
    marks, grid = market(data["recovery"][name], tickets, rates, cache)
    actual = {t["event"]: t for t in tickets if not t["draw"]}
    facts = {
        r["event"]: features(r, cache[window(actual[r["event"]])][1]) for r in rows
    }
    version, gates = vector_masks(facts)
    batches, curves = {}, {}
    for rule in RULES:
        selected = [t for t in tickets if rule in gates[t["event"]]]
        batches[rule], curves[rule] = {}, {}
        for label, items in parent.chain.cc.groups(selected):
            account = c.allocate(items, marks, grid, sample_at=slice(None))
            curve = account.pop("sampled_equity")
            if rule == "base" and name != TAIL:
                prior = data["periods"][name]["standalone"][label]
                assert all(prior[k] == account[k] for k in ("trades", "skips", "win"))
                assert [r["event"] for r in prior["accepted"]] == [
                    r["event"] for r in account["accepted"]
                ]
                assert max(abs(prior[k] - account[k]) for k in ("end", "max_dd")) < 1e-9
            batches[rule][label] = account
            curves[rule][label] = (grid, curve)
            if label == "all":
                batches[rule]["independent"] = [
                    {k: t[k] for k in ("event", "net_r", "matches")} for t in items
                ]
    return {
        "version": version,
        "facts": facts,
        "gates": gates,
        "accounts": batches,
    }, curves


def summarize(keys, blocks, curves, groups, config):
    rows = {r["event"]: r for k in keys for r in groups[k][0]}
    tickets = {(t["event"], t["draw"]): t for k in keys for t in groups[k][1]}
    summary = {}
    for rule in RULES:
        parts = [blocks[k]["accounts"][rule] for k in keys]
        record = {}
        for label in ("all", "matched", "random1", "random2"):
            record[label] = aggregate(
                [p[label] for p in parts], [curves[k][rule][label] for k in keys], rows
            )
        independent = [v["net_r"] for p in parts for v in p["independent"]]
        record.update(
            interval(parts, rows, tickets, config),
            signals=len(independent),
            independent_wins=sum(x > 0 for x in independent),
            independent_net_r=sum(independent),
        )
        summary[rule] = record
    return summary


def calculate(cache, root=ROOT):
    import platform

    import nautilus_trader
    import pandas as pd

    config = json.loads((root / "config.json").read_text())
    data, groups = inputs(config)
    assert data["versions"] == [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    for src in (
        Path(c.__file__),
        o.ROOT / "yoyo/layers/l3_backtest/nautilus_independent.py",
    ):
        assert o.sha(src) == data["engine"]["sources"][src.name]
    rates = funding()
    dev, test = config["development"], config["validation"]
    detail, curves = {}, {}
    summary = {}
    for phase, names in (
        ("development", dev),
        ("validation", test),
        ("extension", [TAIL]),
    ):
        for name in names:
            detail[name], curves[name] = evaluate(
                name, groups[name], data, rates[name], cache
            )
        summary[phase] = summarize(names, detail, curves, groups, config)
        if phase == "development":
            chosen = choose(summary[phase])
            lock = {
                "selected": chosen,
                "config": o.sha(root / "config.json"),
                "development": hashlib.sha256(c.pack(summary[phase])).hexdigest(),
            }
            lock_file = root / "selection.json"
            content = json.dumps(lock, indent=2) + "\n"
            if lock_file.exists():
                assert lock_file.read_text() == content
            else:
                lock_file.write_text(content)
            print("Locked before validation:", chosen, flush=True)
    summary["combined"] = summarize(dev + test, detail, curves, groups, config)
    summary["selected"] = chosen
    summary["validation_pass"] = bool(chosen and qualify(summary["validation"][chosen]))
    content = c.pack(
        {
            "periods": detail,
            "windows": data["windows"],
            "marks": [
                [*key, source, hashlib.sha256(bars.astype("<f8").tobytes()).hexdigest()]
                for key, (source, bars) in sorted(cache.items())
            ],
        }
    )
    output = root / "okx26-m1d-confluence.json.gz"
    if output.exists():
        assert output.read_bytes() == content
    else:
        output.write_bytes(content)
    summary = json.loads(gzip.decompress(c.pack(summary)))
    if (root / "summary.json").exists():
        stored = json.loads((root / "summary.json").read_text())
        assert all(stored[k] == v for k, v in summary.items())
        print("Reproduced", o.sha(output))
        return
    summary.update(
        files={p.name: o.sha(p) for p in (root / "config.json", lock_file, output)},
        code=subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        created_utc=datetime.now(timezone.utc).isoformat(),
        versions=data["versions"],
        vectorbt=detail["winter"]["version"],
        n_marks=len(cache),
        costs=data["costs"],
        inputs=data["inputs"],
        windows=data["windows"],
        source=o.sha(Path(__file__)),
        training_eligible=False,
        production_eligible=False,
    )
    (root / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
    )


def run(cache=None):
    from . import m1_five_fifteen as direct

    _, groups = inputs(json.loads((ROOT / "config.json").read_text()))
    wanted = {window(t) for _, ts in groups.values() for t in ts}
    if cache is None:
        pairs = [
            (None, {"symbol": s, "origin": l, "t": u}, None, None)
            for s, l, u in sorted(wanted)
        ]
        cache = direct.load(pairs)
    assert set(cache) == wanted
    for (_, l, u), (_, bars) in cache.items():
        assert direct.valid(bars, l, u)
    payload = c.pack(
        [[*k, source, bars.tolist()] for k, (source, bars) in cache.items()]
    )
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "calculate"],
        input=payload,
        check=True,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["calculate"]:
        calculate(
            {
                (s, l, u): (src, np.asarray(bars))
                for s, l, u, src, bars in json.loads(
                    gzip.decompress(sys.stdin.buffer.read())
                )
            }
        )
    else:
        run()

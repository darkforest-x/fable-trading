"""Order the M5 closes within the original M1-D signal, before any new quote.

Replay the pooled paid OKX60 books and use the original Swift/Nautilus path
on the additional 34-name universe in an earlier, disjoint year. The secondary
liquidity slice never chooses the strategy. All processing is research-only.
"""

from __future__ import annotations

import gzip
import json
import platform
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import m1d_prior_turnover as w

d, h, r, o, c, m, x = w.d, w.h, w.r, w.o, w.c, w.m, w.x
ROOT = w.ROOT.parent / "exp-spike-m1d-m5-hold-okx60-20261223-v1"
EARLY = ROOT / "earlier"
MODULE = "yoyo.research_workspace.spike_goal.m1d_m5_hold"
LABELS = ("all60", "held", "prior20", "held20")
read = r.scoped(x.unpack, ROOT=EARLY)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    src = w.feed.config()
    assert cfg["parent"] == w.ROOT.name and cfg["parent_hash"] == o.sha(
        w.ROOT / "summary.json"
    )
    assert cfg["history_utc"] == src["dates_utc_exclusive"]
    assert cfg["dates_utc_exclusive"][-1] == cfg["history_utc"][0]
    assert cfg["symbols"] == src["other"]
    assert cfg["arms"] == ["base", "all60", "held"]
    for k in ("risk", "costs", "controls", "fixed"):
        assert cfg[k] == src[k]
    return cfg


def subbars(t, bars, original):
    """Use only M5 highs and closes opened in [t-15m,t) and the known box edge."""
    if t % o.QUARTER:
        raise ValueError("Expected an M15 close")
    i, j = bars[:, 0].searchsorted([t - o.QUARTER, t])
    sub = bars[i:j]
    if not np.array_equal(sub[:, 0], np.arange(t - o.QUARTER, t, o.FIVE)):
        raise ValueError("Incomplete M5 confirmation")
    if not np.isfinite(sub[:, [2, 4]]).all() or not (sub[:, 2] >= sub[:, 4]).all():
        raise ValueError("Invalid high or close")
    if (max(sub[:, 2]), sub[-1, 4]) != (original[9], original[1]):
        raise ValueError("Archived M15 differs")
    return [float(v) for v in (*sub[:, 2], *sub[:, 4], original[8])]


def held(high1, high2, close2, close3, edge):
    """One extra M5 close below the upper edge after contact in M5 one or two."""
    return ((high1 >= edge) | (high2 >= edge)) & (close2 < edge) & (close3 < edge)


def masks(paths, prior=None):
    script = """
import json,sys,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_m5_hold import held
x=np.asarray(json.load(sys.stdin),dtype=float)
v=vbt.IndicatorFactory(input_names=['h1','h2','cl2','cl3','edge'],output_names=['ok'])
gate=v.from_apply_func(held).run(*x.T).ok
print(json.dumps([vbt.__version__,gate.to_numpy().reshape(-1).tolist()]))
"""
    data = [[v[k] for k in (0, 1, 4, 5, 6)] for v in paths.values()]
    ver, passed = json.loads(
        subprocess.check_output(
            [str(Path.home() / ".local/bin/vectorbt-python"), "-c", script],
            input=json.dumps(data).encode(),
        )
    )
    assert passed == [held(*row) for row in data]
    if prior is not None:
        assert prior.keys() == paths.keys()
    tags = {}
    for (key, v), ok in zip(paths.items(), passed):
        edge = max(v[:3]) >= v[6] > v[5]
        assert not ok or edge
        labels = ["all60"] if edge else []
        if prior is not None:
            assert ("all60" in prior[key]) == edge
            if "prior20" in prior[key]:
                assert edge
                labels.append("prior20")
        else:
            labels.insert(0, "base")
        if ok:
            labels.append("held")
            if "prior20" in labels:
                labels.append("held20")
        tags[key] = labels
    return ver, tags, paths


def extract(frames, lookup):
    paths = {}
    for n, ((rows, orders), _, _, facts) in frames.items():
        tickets = {t["event"]: t for t in orders if not t["draw"]}
        for row in rows:
            key = row["event"]
            if key not in facts:
                continue
            t = row["t"]
            assert row["entry_time"] == tickets[key]["time"] == t + o.FIVE
            assert key not in paths and row["high"] == facts[key][8]
            paths[key] = subbars(t, lookup(n, tickets[key]), facts[key])
    assert len(paths) == sum(len(v[3]) for v in frames.values())
    return paths


def existing():
    history = w.feed.existing()

    def load(stem):
        return w.feed.archived(w.ROOT, "okx60-" + stem + ".json.gz")

    extra = w.feed.right_group(
        load("new-inputs")["period"],
        load("new-signals")["second"],
        load("new-orders")["book"],
        load("accounts")["new_only"]["accounts"]["primary"]["all60"],
    )
    assert history["primary"][1] is None
    history["primary"] = (history["primary"][0], extra)
    return history


def history_run(cache):
    import nautilus_trader
    import pandas as pd

    cfg = config()
    parent = json.loads((w.ROOT / "summary.json").read_text())
    assert parent["versions"] == [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    for file, sha in parent["files"].items():
        assert o.sha(w.ROOT / file) == sha
    proof = w.checks(cache)
    assert set(map(tuple, w.read("okx60-old-marks.json.gz"))) <= set(map(tuple, proof))
    frames, receipts = {}, {}
    for n, pair in existing().items():
        (left, first), (right, second) = [w.restore(item, cache) for item in pair]
        frames[n] = w.combine(left, right)
        receipts[n] = {
            "book": {"alternative": first["alternative"] + second["alternative"]}
        }
    assert tuple(frames) == w.NAMES
    paths = extract(frames, lambda n, t: cache[m.rule.window(t)][1])
    original = w.read("okx60-accounts.json.gz")
    previous = original["merged"]
    gating = masks(paths, previous["gates"])
    total, record, groups, curves = r.scoped(w.evaluate, LABELS=LABELS)(frames, gating)
    assert (
        previous["facts"] == record["facts"]
        and previous["version"] == record["version"]
    )
    for n, books in previous["accounts"].items():
        for tag, ledger in books.items():
            assert ledger == record["accounts"][n][tag]
    for item in total.values():
        del item["pass"]
    for tag, report in parent["total"].items():
        assert json.loads(gzip.decompress(c.pack(total[tag]))) == report
    periods = {}
    calc = r.scoped(h.summarize, ARMS=LABELS)
    for phase, names in zip(
        ("first_year", "second_year", "last_half"),
        (w.NAMES[:2], w.NAMES[2:4], w.NAMES[4:]),
    ):
        scores = calc(names, groups, record["accounts"], curves)
        if len(names) == 1:
            for item in scores.values():
                item["pass"] = w.half_pass(item)
        periods[phase] = scores
    family = {
        s: "OKX34" if s in cfg["symbols"] else "OKX26"
        for s in w.feed.config()["symbols"]
    }
    for tag in ("held", "held20"):
        r.scoped(w.export, ROOT=ROOT)(
            record, groups, total, tag, original["events"], family
        )
    h.save(
        ROOT / "okx60-accounts.json.gz",
        {"record": record, "subbars": paths, "windows": proof},
    )
    result = {
        "total": total,
        "periods": periods,
        "exit_audit": x.details(total, frames, receipts, record),
        "checks": {
            "windows": len(proof),
            "events": len(paths),
            "parent_accounts": len(frames) * 2 * len(h.GROUPS),
        },
        "versions": parent["versions"],
        "vectorbt": gating[0],
    }
    h.save(ROOT / "okx60-result.json.gz", result)


def pay(cache):
    payload = [
        [s, int(a), int(z), src, x.tolist()]
        for (s, a, z), (src, x) in sorted(cache.items())
    ]
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "history"],
        input=c.pack(payload),
        check=True,
    )


def funding(feed):
    """Preserve published payment time, including seconds after the slot in 2023."""
    raw, hashes = {}, {}
    assert set(feed.rates) == set(feed.fees)
    for (s, _), (rows, url, digest) in sorted(feed.rates.items()):
        hashes[url] = digest
        for stamp, rate in rows:
            h.funding.f.merge(raw.setdefault(s, {}), stamp, rate)
    following = w.feed.archived(w.b.ROOT, "okx34-inputs.json.gz")["periods"]["first"]
    r.scoped(h.attach_rates, data=SimpleNamespace(source=lambda: following))(
        feed.qs, raw
    )
    return dict(sorted(hashes.items()))


def reference(feed):
    """Close the one pre-holdout BTC context gap using OKX with both neighbors."""

    def load(s, k, a, z):
        assert s == d.REFERENCE and k == "5m"
        gap = 1687472100000
        left, src = d.data.local(s, k, a, gap)
        right, _ = d.data.local(s, k, gap + o.FIVE, z)
        page, _ = d.data.api(feed.client, s, k, gap - o.FIVE, gap + 2 * o.FIVE)
        d.data.check(page, gap - o.FIVE, gap + 2 * o.FIVE, o.FIVE)
        assert np.array_equal(page[[0, -1], :5], np.stack([left[-1, :5], right[0, :5]]))
        return np.vstack((left, page[1], right)), src + " + OKX native M5 at " + str(
            gap
        )

    data = SimpleNamespace(**dict(vars(d.data), local=load))
    bind = SimpleNamespace(**dict(vars(d), data=data))
    return r.scoped(w.b.hist.reference, d=bind)(feed)


def earlier(feed, benchmark, coverage):
    EARLY.mkdir(exist_ok=True)
    mirror = EARLY / "config.json"
    if not mirror.exists():
        mirror.write_bytes((ROOT / "config.json").read_bytes())
    assert o.sha(mirror) == o.sha(ROOT / "config.json")
    h.save(EARLY / "okx34-recovery.json.gz", coverage)

    def build(fx):
        markets, doc = r.scoped(d.build, funding=funding)(fx)
        assert all(not v["residual_m15_diffs"] for v in doc["checks"].values())
        return markets, doc

    bind = SimpleNamespace(**dict(vars(d), config=config, build=build))
    run = r.scoped(x.run, ROOT=EARLY, d=bind, unpack=read, MODULE=MODULE)
    run(feed, benchmark)


def settle(prices):
    """Reuse the original transfer builder, including full receipt reconciliation."""

    def evaluation(frames, arms):
        arrays = {
            n: {s: np.asarray(v) for s, v in group.items()}
            for n, group in prices.items()
        }
        paths = extract(frames, lambda n, t: arrays[n][t["symbol"]])
        h.save(EARLY / "okx34-subbars.json.gz", paths)
        return r.scoped(w.evaluate, LABELS=arms)(frames, masks(paths))

    data = SimpleNamespace(**dict(vars(d), config=config))
    engine = SimpleNamespace(**dict(vars(m), portfolio=evaluation))
    report = r.scoped(x.report_csv, ROOT=EARLY)
    r.scoped(x.settle, ROOT=EARLY, d=data, m=engine, unpack=read, report_csv=report)(
        prices
    )


def finish():
    cfg = config()
    past = json.loads((EARLY / "summary.json").read_text())
    for f, sha in past["files"].items():
        assert o.sha(EARLY / f) == sha
    history = r.scoped(x.unpack, ROOT=ROOT)("okx60-result.json.gz")
    assert (
        past["versions"] == history["versions"]
        and past["vectorbt"] == history["vectorbt"]
    )
    periods = history["periods"]
    periods["separate_34"] = past["result"]
    files = [
        ROOT / "config.json",
        *sorted(ROOT.glob("okx60-*")),
        *sorted(EARLY.glob("*")),
    ]
    out = {
        **history,
        "earlier_exit_audit": past["exit_audit"],
        "earlier_checks": past["checks"],
        "passed": all(res["held"]["pass"] for res in periods.values()),
        "files": {str(p.relative_to(ROOT)): o.sha(p) for p in files},
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path,
                [
                    __file__,
                    w.__file__,
                    w.feed.__file__,
                    w.b.hist.__file__,
                    d.__file__,
                    h.__file__,
                    m.__file__,
                    c.__file__,
                    x.__file__,
                    r.__file__,
                    m.rule.__file__,
                ],
            )
        },
        "parent": cfg["parent_hash"],
        "risk": cfg["risk"],
        "costs": cfg["costs"],
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "training_eligible": False,
        "production_eligible": False,
    }
    path = ROOT / "summary.json"
    if path.exists():
        prior = json.loads(path.read_text())
        assert all(
            prior[k] == v for k, v in out.items() if k not in ("code", "created_utc")
        )
    else:
        path.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def run():
    cfg = config()
    fx = d.Feed(d.periods(o.load_adapter()[1], cfg))
    with ThreadPoolExecutor(5) as pool:
        jobs = [pool.submit(fx.collect, k) for k in ("hours", "months", "fees")]
        window = pool.submit(w.feed.fetch_slices, existing(), d.audit.base.History())
        btc = pool.submit(reference, fx)
        for job in jobs:
            job.result()
        coverage = w.b.hist.repair(fx)
        pay(window.result())
        earlier(fx, btc.result(), coverage)
    finish()


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    elif sys.argv[1:] == ["history"]:
        doc = json.loads(gzip.decompress(sys.stdin.buffer.read()))
        history_run({(s, a, z): (src, np.asarray(x)) for s, a, z, src, x in doc})
    else:
        run()

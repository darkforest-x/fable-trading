"""Fixed M1-D early calendar check using original native tickets and paid marks."""

from __future__ import annotations

import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from . import m1d_held_path as z

q, w, m, h, r, o, c, a = z.q, z.w, z.m, z.h, z.r, z.o, z.c, z.a
d = w.d
ROOT = z.ROOT.parent / "exp-spike-m1d-held-2022-okx60-20261223-v1"
EARLY = ROOT / "earlier"
POOLED = ROOT / "pooled"
MODULE = "yoyo.research_workspace.spike_goal.m1d_held_2022"
START, END = map(o.millis, ("2022-05-16", "2023-06-01"))
read = r.scoped(w.x.unpack, ROOT=EARLY)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    for p in (z.ROOT, q.ROOT, a.ROOT, m.ROOT):
        assert cfg["parents"][p.name] == o.sha(p / "summary.json")
    upstream = z.config()
    for field in ("risk", "costs", "fixed", "controls"):
        assert cfg[field] == upstream[field]
    assert cfg["dates_utc_exclusive"] == m.config()["dates_utc_exclusive"]
    assert cfg["dates_utc_exclusive"][-1] == upstream["dates_utc_exclusive"][0]
    assert cfg["combined_arms"] == upstream["arms"] == list(q.ARMS)
    for field in ("arms", "symbols"):
        assert cfg[field] == a.config()[field]
    return cfg


def clock(stem):
    return w.feed.archived(m.ROOT, "okx26-clock-" + stem + ".json.gz")


def old():
    packets, books = clock("signals"), clock("orders")
    periods, accounts = clock("inputs")["periods"], clock("accounts")["accounts"]
    groups = {}
    for n, k in zip(h.KEYS, m.NEW):
        feed, _ = m.rule.parent.upper.quote.lb.executable(packets[n])
        rows = m.rule.parent.sample("prior", feed["batches"], -1)
        book = books[k]["book"]
        groups[n] = (
            (
                book,
                (rows, book["tickets"]),
                periods[n]["funding"],
                accounts[k]["m15_edge_reject"],
            ),
            None,
        )
    return groups


def earlier():
    return r.scoped(q.earlier, a=SimpleNamespace(EARLY=EARLY), old=old)()


def rank_context():
    previous = w.feed.archived(q.ROOT, "okx60-ranks.json.gz")
    prior = {
        "weekly": previous["weekly"],
        "daily": {
            s: {"first": min(map(int, v)) if v else END}
            for s, v in previous["daily"].items()
        },
    }
    api = SimpleNamespace(
        config=w.feed.config, archived=lambda *args: prior, history=w.feed.history
    )
    return {"START": START, "END": END, "w": SimpleNamespace(**dict(vars(w), feed=api))}


def volumes():
    return r.scoped(q.volumes, **rank_context())()


def weeks(raw):
    return r.scoped(q.weeks, **rank_context())(raw)


def funding(feed):
    raw, hashes = {}, {}
    assert set(feed.rates) == set(feed.fees)
    for (s, _), (rows, url, digest) in sorted(feed.rates.items()):
        hashes[url] = digest
        for stamp, rate in rows:
            h.funding.f.merge(raw.setdefault(s, {}), stamp, rate)
    following = a.read("okx34-inputs.json.gz")
    r.scoped(m.attach, prior=lambda stem: following)(feed.qs, raw)
    return dict(sorted(hashes.items()))


def reference(feed):
    def load(s, k, left, end):
        assert s == d.REFERENCE and k == "5m"
        return d.data.api(feed.client, s, k, left, end)

    data = SimpleNamespace(**dict(vars(d.data), local=load))
    return r.scoped(w.b.hist.reference, d=SimpleNamespace(**dict(vars(d), data=data)))(
        feed
    )


def repair22(feed):
    def recover(item):
        (kind, (symbol, month)), reason = item
        assert kind == "months" and reason == "AssertionError"
        saved = {}

        def page(client, s, k, left, end):
            assert s == symbol and k == "5m" and end == left + w.o.FIVE
            if left not in saved:
                z = min(left + 300 * w.o.FIVE, feed.bounds[s, k][1])
                x, _ = w.d.data.api(client, s, k, left, z)
                w.d.data.check(x, left, z, w.o.FIVE)
                saved.update({int(row[0]): row for row in x})
            return saved[left][None, :], w.d.data.ENDPOINT

        data = SimpleNamespace(**dict(vars(w.d.data), api=page))
        bind = SimpleNamespace(**dict(vars(w.d), data=data))
        values, info = w.r.scoped(w.b.hist.recover_month, d=bind)(feed, symbol, month)
        feed.chunks[symbol, month] = values
        return symbol + "/" + month, info

    with ThreadPoolExecutor(4) as threads:
        return dict(threads.map(recover, sorted(feed.failures.items())))


def replace_invalid(feed):
    """Keep every failed minute aggregate, then require a complete OKX M5 replacement."""
    import numpy as np

    audit = []
    for (s, month), (x, *_) in sorted(feed.chunks.items()):
        invalid = (x[:, 2] < np.maximum(x[:, 1], x[:, 4])) | (
            x[:, 3] > np.minimum(x[:, 1], x[:, 4])
        )
        for i in np.flatnonzero(invalid):
            stamp = int(x[i, 0])
            actual, src = d.data.api(feed.client, s, "5m", stamp, stamp + o.FIVE)
            d.data.check(actual, stamp, stamp + o.FIVE, o.FIVE)
            audit.append([s, month, src, x[i].tolist(), actual[0].tolist()])
            x[i] = actual[0]
    return audit


def differences(feed):
    """Retain native M5 as the execution feed. Verify both official interval series."""
    import numpy as np

    rows = []
    for s, (x, info) in sorted(feed.verified.items()):
        stamps = info["residual_m15_diffs"]
        if not stamps:
            continue
        direct, _ = d.read_file(s, "15m")
        for t in stamps:
            assert o.millis("2022-12-18") <= t < o.millis("2022-12-19"), (s, t)
            i = x[:, 0].searchsorted(t)
            bars = x[i : i + 3]
            five, _ = d.data.api(feed.client, s, "5m", t, t + o.QUARTER)
            quarter, _ = d.data.api(feed.client, s, "15m", t, t + o.QUARTER)
            d.data.check(five, t, t + o.QUARTER, o.FIVE)
            d.data.check(quarter, t, t + o.QUARTER, o.QUARTER)
            assert np.array_equal(five, bars)
            assert np.array_equal(
                quarter[0, :5], direct[direct[:, 0].searchsorted(t), :5]
            )
            rows.append(
                {
                    "symbol": s,
                    "stamp": t,
                    "m5": five.tolist(),
                    "m15": quarter[0].tolist(),
                    "traded": d.traded_bars(five, 3)[0].tolist(),
                }
            )
    return rows


def transfer(feed, benchmark, coverage, invalid, disputes):
    EARLY.mkdir(exist_ok=True)
    cfg = ROOT / "config.json"
    mirror = EARLY / "config.json"
    if not mirror.exists():
        mirror.write_bytes(cfg.read_bytes())
    assert o.sha(mirror) == o.sha(cfg)
    h.save(EARLY / "okx34-recovery.json.gz", coverage)
    h.save(EARLY / "okx34-disputes.json.gz", {"invalid": invalid, "disputes": disputes})

    def build(fx):
        markets, doc = r.scoped(d.build, funding=funding)(fx)
        missing = {
            (s, t) for s, v in doc["checks"].items() for t in v["residual_m15_diffs"]
        }
        assert missing == {(v["symbol"], v["stamp"]) for v in disputes}
        return markets, doc

    bind = SimpleNamespace(**dict(vars(d), config=config, build=build))
    r.scoped(w.x.run, ROOT=EARLY, d=bind, unpack=read, MODULE=MODULE)(feed, benchmark)


def overlap(marks, disputes):
    """Include the M5 feature lookback, delayed quote and full native holding window."""
    return [
        [s, t, left, end]
        for s, left, end, *_ in marks
        for t in [row["stamp"] for row in disputes if row["symbol"] == s]
        if left < t + o.QUARTER and t < end
    ]


def aggregate(payload):
    POOLED.mkdir(exist_ok=True)
    path = POOLED / "config.json"
    if not path.exists():
        path.write_bytes((ROOT / "config.json").read_bytes())
    assert o.sha(path) == o.sha(ROOT / "config.json")
    proxy = SimpleNamespace(**dict(vars(a), EARLY=EARLY, read=read))
    r.scoped(
        q.settle, ROOT=POOLED, config=config, earlier=earlier, weeks=weeks, a=proxy
    )(payload)
    early, pooled = [
        json.loads((loc / "summary.json").read_text()) for loc in (EARLY, POOLED)
    ]
    for loc, manifest in [(EARLY, early), (POOLED, pooled)]:
        for f, digest in manifest["files"].items():
            assert o.sha(loc / f) == digest
    info = read("okx34-disputes.json.gz")
    wrong = overlap(payload["marks"], info["disputes"])
    funding_rows = {
        (s, int(t))
        for group in read("okx34-inputs.json.gz")["periods"].values()
        for s, series in group["funding"].items()
        for t, _ in series["prints"]
    }
    out = dict(pooled)
    primary = "held20"
    out["passed"] = bool(
        pooled["total"][primary]["pass"]
        and all(part[primary]["pass"] for part in pooled["periods"].values())
        and not wrong
    )
    out["parents"] = config()["parents"]
    out["transfer_unranked"] = early["result"]
    out["checks"] = {
        **out["checks"],
        "disputes": len(info["disputes"]),
        "invalid_aggregates": len(info["invalid"]),
        "dispute_overlaps": wrong,
        "funding_prints_34": len(funding_rows),
        "max_funding_delay_ms_34": max(t % h.funding.f.EIGHT for _, t in funding_rows),
    }
    out["files"] = {
        str(p.relative_to(ROOT)): o.sha(p)
        for p in [
            ROOT / "config.json",
            *sorted(POOLED.glob("*")),
            *sorted(EARLY.glob("*")),
        ]
        if p.is_file()
    }
    out["sources"] = {
        **early["sources"],
        **pooled["sources"],
        Path(__file__).name: o.sha(Path(__file__)),
        Path(q.__file__).name: o.sha(Path(q.__file__)),
    }
    path = ROOT / "summary.json"
    if path.exists():
        assert json.loads(path.read_text()) == out
    else:
        path.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def pay(raw, cache):
    r.scoped(q.pay, MODULE=MODULE)(raw, cache)


def run():
    feed = d.Feed(d.periods(o.load_adapter()[1], config()))
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(feed.collect, ("hours", "months", "fees")))
    coverage = repair22(feed)
    invalid = replace_invalid(feed)
    d.verify_fives(feed)
    transfer(feed, reference(feed), coverage, invalid, differences(feed))
    pay(volumes(), w.feed.fetch_slices(earlier(), d.audit.base.History()))


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        payload = json.loads(gzip.decompress(sys.stdin.buffer.read()))
        if "daily" in payload:
            aggregate(payload)
        else:
            assert set(payload) == set(h.KEYS)
            r.scoped(a.settle, EARLY=EARLY, config=config, read=read)(payload)
    else:
        run()

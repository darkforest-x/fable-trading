"""Restore M1 V4.2 on the wider OKX year. Retain paid D and original 26 receipts.

Only closed native bars enter the desk. No candle cache is written. The old
weekly coverage tables define availability, including listing warmup.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

import numpy as np

from . import m1_family_held as family
from . import m1d_turnover_pool as prior

a, tr, h, w, r, o = prior.a, prior.tr, prior.h, prior.w, prior.r, prior.o
mk, c = tr.mk, family.c
ROOT = prior.ROOT.parent / "exp-spike-m1-four-book-okx82-20261223-v1"
MOD = "yoyo.research_workspace.spike_goal.m1_four_feed"
HALVES = a.HALVES
NAMES = family.NAMES
OLD = ("A", "B", "C", "D")


def read(name):
    return json.loads(gzip.decompress((ROOT / name).read_bytes()))


def digest(x):
    return hashlib.sha256(x.astype("<f8").tobytes()).hexdigest()


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    for src in (family, prior, prior.pf.rv):
        assert cfg["parents"][src.ROOT.name] == o.sha(src.ROOT / "summary.json")
    pinned = json.loads((prior.ROOT / "config.json").read_text())
    for field in ("risk", "costs", "controls"):
        assert cfg[field] == pinned[field]
    assert (
        cfg["dates"]
        == json.loads((family.ROOT / "config.json").read_text())["dates_utc_exclusive"]
    )
    return cfg


def markets():
    names = sorted(w.feed.config()["other"] + tr.config()["symbols"])
    qs = tr.periods({"symbols": names}, a.read(a.RANKS))
    out = [mk.Market(q) for q in qs]
    out[1].rest, out[1].static = out[0].rest, out[0].static
    return out


def retrieve(m, s, left, end, fixes=()):
    """Monthly confirmed minutes to M5, exact M5 API for missing spans and known corrections."""
    chunks, audit = [], []
    for month in mk.months(left, end):
        l, u = mk.boundary(month)
        i, j = max(l, left), min(u, end)
        src = m.done.get(("months", s, month))
        if src:
            x = src[0]
            x = x[(x[:, 0] >= i) & (x[:, 0] < j)]
        if not src or len(x) != (j - i) // o.FIVE:
            x, _ = mk.local_or_native(m.rest, s, "5m", i, j)
            audit.append([month, i, j, "native"])
        else:
            audit.append([month, i, j, src[2]])
        mk.DATA.check(x, i, j, o.FIVE)
        chunks.append(x)
    arr = np.vstack(chunks)
    for t in fixes:
        if left <= t < end:
            arr[(t - left) // o.FIVE] = mk.local_or_native(
                m.rest, s, "5m", t, t + o.FIVE
            )[0][0]
    mk.DATA.check(arr, left, end, o.FIVE)
    return arr, audit


def wider(m, n, parts):
    """Recheck every common OHLC hash against already settled D instruments."""
    pins = {s: z for p in parts[1:] for s, z in p[0]["instruments"].items()}
    changed = w.feed.archived(w.b.x.ROOT, "okx34-inputs.json.gz")["checks"]

    def one(s):
        ((start, cut),) = m.windows[s, "5m"]
        if s == mk.REF:
            left, end = start, cut
        else:
            span = m.q["spans"][s]
            left, end = min(start, span["left"] - 289 * o.FIVE), span["end"]
        core, proof = retrieve(
            m, s, left, end, changed.get(s, {}).get("price_changes", [])
        )
        scan = core[(core[:, 0] >= start) & (core[:, 0] < cut)]
        m.done["checked", s, start, cut] = (scan, proof)
        if s != mk.REF:
            lo = span["left"] - 289 * o.FIVE
            arr = core[core[:, 0] >= lo, :5]
            if s in pins:
                assert (
                    pins[s]["start"] == span["left"]
                    and digest(arr) == pins[s]["ohlc_sha256"]
                ), (s, n, digest(arr))
            return s, arr
        return s, None

    with ThreadPoolExecutor(5) as pool:
        return {
            s: x for s, x in pool.map(one, [mk.REF, *m.q["symbols"]]) if x is not None
        }


def old_keys(books, history):
    return {
        family.m.rule.window(t)
        for b in books.values()
        for t in b["tickets"]
        if t["event"].startswith("V4.2/") and t["model"].startswith("M1-")
    } | {family.m.rule.window(t) for n in NAMES for t in history[n][0][1][1]}


def old_marks(m, keys):
    """Use local complete windows first. Fetch only exact missing intervals on archive failure."""
    from . import m1_five_fifteen as direct

    def one(s):
        wanted = sorted(k for k in keys if k[0] == s)
        local = []
        for kind in (
            "kline_fetched",
            "crypto/market/kline_deep_5m",
            "kline_preholdout_okx_5m",
        ):
            for path in sorted(
                (o.ROOT / "data" / kind).glob(f"okx_{s.replace('-', '_')}_5m_*.csv")
            ):
                local.append(
                    np.loadtxt(path, delimiter=",", skiprows=1, usecols=range(5))
                )
        found = {}
        for key in wanted:
            _, i, j = key
            for x in local:
                lo, hi = x[:, 0].searchsorted([i, j])
                if direct.valid(x[lo:hi], i, j):
                    found[key] = ("local", x[lo:hi].copy())
                    break
            else:
                x, _ = retrieve(m, s, i, j)
                found[key] = ("archive+native", x[:, :5])
        return found

    with ThreadPoolExecutor(5) as pool:
        return {
            k: v
            for z in pool.map(one, sorted({s for s, _, _ in keys}))
            for k, v in z.items()
        }


def signed_rows(batches, period):
    return list(
        c.first_events(
            [
                v
                for b in batches
                if b["period"] == period
                for v in b["rows"]
                if v["arm"] == "V4.2" and v["model"] in {"M1-" + s for s in OLD}
            ]
        )
    )


def scan(markets):
    build, desk, paper = o.load_adapter()
    meta = r.ctx.p.archive(family.receipts.SOURCE, family.payer.CONTEXT)["fixed"][
        "native"
    ]
    packets = {}
    with tempfile.TemporaryDirectory() as tmp:
        exe = r.ctx.h.native(
            build, Path(tmp) / "single", r.ctx.single.chart.source(), meta, False
        )
        for n, m in zip(HALVES, markets):
            book, checks = mk.pack_charts(m)
            q = deepcopy(m.q)
            assert q["minimum_stop"] == paper.MIN_STOP_FRACTION
            names = q["symbols"]
            q["symbols"] = [mk.REF, *names]
            fw = r.memory(desk, book)
            for b in q["schedule"]:
                for k in ("feed_sha", "clip_sha", "prefix_check"):
                    b.pop(k, None)
            h.stamp(fw, q)
            out = {
                "symbols": q["symbols"],
                "first": q["first"],
                "windows": q["windows"],
                "minimum_stop": q["minimum_stop"],
                "batches": [],
            }

            def single(exe, fw, symbols, b):
                batch = r.ctx.single.scan(exe, fw, symbols, b)
                if b.get("prefix_check"):
                    clip = r.ctx.single.scan(exe, fw, symbols, b, True)
                    assert clip["rows"] == [
                        row for row in batch["rows"] if row["t"] <= b["prefix_check"]
                    ]
                    batch["clipped"] = len(clip["rows"])
                return dict(b, **batch)

            r.ctx.half.run(q["schedule"], out, exe, fw, fn=single)
            w.x.strip_benchmark({n: out}, names)
            for b in out["batches"]:
                b["rows"] = [
                    v
                    for v in b["rows"]
                    if v["arm"] == "V4.2" and v["model"].startswith("M1-")
                ]
            r.ctx.radar.decisions(out["batches"], fw, q["minimum_stop"], q["windows"])
            packets[n] = {
                "packet": out,
                "checks": checks,
                "native": meta,
                "warmup": m.q["warmup_exclusions"],
            }
    return packets


def standard(packet):
    trade, excluded = w.x.precision(family.m.rule.parent.upper.quote.lb.executable)(
        packet
    )
    rows = signed_rows(trade["batches"], "prior")
    assert all(t["arm"] == "V4.2" and t["model"][:3] == "M1-" for t in rows)
    return trade, rows, excluded


def inputs(m, n, parts, prices):
    q = deepcopy(m.q)
    q["bars"] = {s: {"ohlc_sha256": digest(x)} for s, x in prices.items()}
    q["funding"] = {s: f for part in parts[1:] for s, f in part[2].items()}
    extra = {}
    for s in sorted(set(q["symbols"]) - set(q["funding"])):
        left, end = q["windows"]["prior"]
        assert n == "preceding" and q["spans"][s]["left"] == left
        q["funding"][s], extra[s] = tr.ai.stamps(m, s, left, end)
    assert set(q["funding"]) == set(q["symbols"]) == set(q["bars"])
    return {"q": q, "fees": extra}


def settle(n, prices):
    import platform

    import nautilus_trader
    import pandas as pd

    q = read(f"okx82-{n}-inputs.json.gz")["q"]
    assert q["versions"] == [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    assert q["risk"] == config()["risk"] and q["costs"] == [c.MAKER, c.TAKER, c.SLIP]
    feed, rows, excluded = standard(read(f"okx82-{n}-scan.json.gz")["packet"])
    arrays = {s: np.array(x) for s, x in prices.items()}
    name = f"okx82-{n}-orders.json.gz"
    if (ROOT / name).exists():
        result = read(name)
        book = result["book"]
        assert excluded == result["excluded"]
    else:
        book = w.x.ledger(q, feed, arrays)
    assert {t["event"] for t in book["tickets"] if not t["draw"]} == {
        t["event"] for t in rows
    }
    assert all(not t["draw"] or t["matches"] == 2 for t in book["tickets"])
    assert all(
        digest(arrays[s]) == meta["ohlc_sha256"] == q["bars"][s]["ohlc_sha256"]
        for s, meta in book["instruments"].items()
    )
    h.save(ROOT / name, {"book": book, "excluded": excluded})


def build_half(n, m, prices, parts):
    cfg = config()
    assert sorted(m.q["symbols"]) == cfg["extra"]
    scan_name = f"okx82-{n}-scan.json.gz"
    if not (ROOT / scan_name).exists():
        output = r.scoped(scan, HALVES=(n,))([m])[n]
        h.save(ROOT / scan_name, output)
    else:
        assert read(scan_name)["checks"] == json.loads(json.dumps(mk.pack_charts(m)[1]))
    h.save(ROOT / f"okx82-{n}-inputs.json.gz", inputs(m, n, parts, prices))
    if not (ROOT / f"okx82-{n}-orders.json.gz").exists():
        subprocess.run(
            [str(Path.home() / ".local/bin/nautilus-python"), "-m", MOD, n],
            input=c.pack({s: x.tolist() for s, x in prices.items()}),
            check=True,
        )


def restore():
    config()
    history = prior.groups()
    output = {}
    for n, m in zip(HALVES, markets()):
        m.run("months")
        found, total = m.run("warm")
        assert found == total, m.errors
        missing = set(m.q["symbols"]) - set().union(
            *(set(part[2]) for part in history[n][1:])
        )
        m.run(
            "fees",
            sorted(
                {(s, mo) for s in missing for mo in mk.months(*m.q["windows"]["prior"])}
            ),
        )
        output[n] = wider(m, n, history[n])
        build_half(n, m, output[n], history[n])
    return output


def restore_marks():
    keys = old_keys(family.sources()[0], prior.e.a.existing())
    m = markets()[0]
    m.run(
        "months",
        sorted(
            {(s, mo) for s, i, j in keys for mo in mk.months(i, j) if mo <= "2026-11"}
        ),
    )
    return old_marks(m, keys)


if __name__ == "__main__":
    assert sys.argv[1] in HALVES
    settle(sys.argv[1], json.loads(gzip.decompress(sys.stdin.buffer.read())))

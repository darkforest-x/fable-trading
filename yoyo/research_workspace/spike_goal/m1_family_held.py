"""Compare signed M1 additions using only paid V4.2 orders and causal M5 prices.

A/B/C use the original single-side H1 range from the desk M15 packets. D keeps
the locked research-only upper recovery. No new matching or account changes.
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

from . import m1d_held_path as z
from . import mac_backward_payer as payer
from . import mac_backward_receipts as receipts

w, h, c, r, o, m = z.w, z.h, z.c, z.r, z.o, z.m
parent = m.rule.parent
ROOT = z.ROOT.parent / "exp-spike-m1-family-held-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1_family_held"
PAID = "374eff6b727a2df2e99cbf687fd544ee958053f3bda3adc837b83a0ed5410aac"
ARMS = ("D", "DA", "DB", "DC", "DABC", "A", "B", "C")
CHOICES = ARMS[1:5]
NAMES = w.NAMES
MODELS = {"M1-A": 1, "M1-B": -1, "M1-C": 1}


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    prior = z.config()
    assert cfg["parent"] == z.ROOT.name and cfg["parent_hash"] == o.sha(
        z.ROOT / "summary.json"
    )
    assert cfg["dates_utc_exclusive"] == prior["dates_utc_exclusive"][2:]
    assert tuple(cfg["arms"]) == ARMS and tuple(cfg["selection"]) == CHOICES
    for k in ("risk", "costs", "controls"):
        assert cfg[k] == prior[k]
    return cfg


def sources():
    """Restore the original research tickets, including separately settled BTC."""
    mc = parent.mac
    desk = mc.fast.single.d
    proof = {}

    def get(path, sha):
        proof[path.name] = sha
        return parent.p.archive(path, sha)

    old = get(receipts.SOURCE, payer.CONTEXT)
    prior = get(payer.SOURCE, PAID)
    assert payer.CONTEXT in prior["inputs"]
    early = get(mc.data.FOLDER / "okx26-early-single.json.gz", mc.data.FEED)
    eb = get(parent.union.ROOT / "okx26-early-mac.json.gz", parent.union.SHA)
    late = get(*mc.data.s.ll.FIXED["15m"])
    packets = (old["fixed"], early, late)
    assert all(
        p["native"]["generated"] == early["native"]["generated"]
        and p["symbols"] == w.feed.config()["old"]
        for p in packets
    )
    assert old["minimum_stop"] == early["minimum_stop"] == late["minimum_stop"]
    quarter = get(desk.cf.BASE / "okx26-chart-monday-capital.json.gz", desk.cf.CAPITAL)
    extra = get(desk.mk.BASE / "okx26-chart-btc-capital.json.gz", desk.mk.BTC)
    for data in (prior, eb, quarter, extra):
        assert (
            data.get("versions", data.get("engine", {}).get("versions"))
            == old["versions"]
        )
        assert data["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP]
        assert data["costs"] == [c.MAKER, c.TAKER, c.SLIP]
        assert data["seed"] == 20261219
    books = {"prior": prior["books"]["fixed"], **eb["periods"]}
    for n in NAMES[-2:]:
        base = quarter["periods"][n]
        combined = desk.mc.joined(base, extra["periods"][n]["increment"])
        books[n] = dict(combined, window=base["window"])
    assert tuple(books) == NAMES
    batches = [
        b for packet in packets for b in packet["batches"] if b["period"] in NAMES
    ]
    return books, batches, proof, old["versions"]


def inputs():
    cfg = config()
    edges = list(map(o.millis, cfg["dates_utc_exclusive"]))
    books, batches, hashes, versions = sources()
    original = z.a.existing()
    locked = w.feed.archived(z.a.ROOT, "okx60-accounts.json.gz")["record"]
    selected = {k for k, v in locked["gates"].items() if "held20" in v}
    ranks = w.feed.archived(w.ROOT, "okx60-prior-ranks.json.gz")["weekly"]
    dataset = {}
    audit = {}
    for i, n in enumerate(NAMES):
        book = books[n]
        old, others = original[n]
        assert (
            book["window"]
            == old[0]["window"]
            == others[0]["window"]
            == edges[i : i + 2]
        )
        long_short = [
            v
            for b in batches
            if b["period"] == n
            for v in b["rows"]
            if v["arm"] == "V4.2" and v["model"] in MODELS
        ]
        rows = list(c.first_events(long_short))
        orders = {
            v["event"]: v
            for v in book["tickets"]
            if v["draw"] == 0
            and v["event"].startswith("V4.2/")
            and v["model"] in MODELS
        }
        assert len(rows) == len(orders) and {v["event"] for v in rows} == set(orders)
        for row in rows:
            t = orders[row["event"]]
            assert row["side"] == MODELS[row["model"]]
            assert (
                row["origin"]
                < row["msb"]
                <= row["plan_time"]
                < row["t"]
                == row["entry_time"] - o.FIVE
            )
            assert (
                row["entry_time"],
                row["entry"],
                row["score"],
                row["side"],
                row["symbol"],
            ) == tuple(t[k] for k in ("time", "price", "score", "side", "symbol"))
            assert row["levels"] == [row["stop"], row["mid"], row["target"]]
        audit[n] = {
            "first": len(rows),
            "matched": sum(v["matches"] == 2 for v in orders.values()),
        }
        rows = [v for v in rows if enough(v, ranks)]
        audit[n]["room_and_rank"] = len(rows)
        keep = {v["event"] for v in rows}
        tickets = [v for v in book["tickets"] if v["event"] in keep]
        instruments = dict(book["instruments"])
        fees = {}
        alt = list(book["alternative"])
        for src, (drows, targets), rates, _ in (old, others):
            fees.update(rates)
            for symbol, v in src["instruments"].items():
                other = instruments.setdefault(symbol, v)
                assert (other["start"], other["ohlc_sha256"]) == (
                    v["start"],
                    v["ohlc_sha256"],
                )
            rows.extend(v for v in drows if v["event"] in selected)
            tickets.extend(v for v in targets if v["event"] in selected)
            alt.extend(src["alternative"])
        assert set(instruments) <= fees.keys()
        dataset[n] = (
            rows,
            tickets,
            {"window": book["window"], "instruments": instruments, "alternative": alt},
            fees,
        )
    assert selected == {
        v["event"]
        for rows, *_ in dataset.values()
        for v in rows
        if v["model"] == "M1-D"
    }
    return dataset, {"sources": hashes, "checks": audit, "versions": versions}


def enough(v, ranks):
    """Use the original signal close, known levels, and last complete UTC week."""
    assert o.millis(v["week"]) <= v["t"] < o.millis(v["week"]) + 8 * w.DAY
    position = ranks[v["week"]].get(v["symbol"], [0])[0]
    sign = v["side"]
    return 1 <= position <= 20 and sign * (v["target"] - v["close"]) >= sign * (
        v["close"] - v["stop"]
    )


def edge(row):
    """Recover the near edge as 2*mid - far edge on the native quote grid."""
    if row["model"] == "M1-D":
        return row["high"]
    digits = 10 if row["symbol"] == "PEPE-USDT-SWAP" else 7
    return round(2 * row["mid"] - row["target"], digits)


def path(row, arr):
    """M5 opens in [t-15m,t) only. Negate lows and closes for long positions."""
    t = row["t"]
    i, j = arr[:, 0].searchsorted([t - o.QUARTER, t])
    seq = arr[i:j]
    if (
        t % o.QUARTER
        or seq.shape != (3, 5)
        or not np.array_equal(seq[:, 0], np.arange(t - o.QUARTER, t, o.FIVE))
        or not np.isfinite(seq).all()
        or (seq[:, 3] <= 0).any()
        or (seq[:, 3] > np.minimum(seq[:, 1], seq[:, 4])).any()
        or (seq[:, 2] < np.maximum(seq[:, 1], seq[:, 4])).any()
        or seq[-1, 4] != row["close"]
    ):
        raise ValueError("Unconfirmed M15 input")
    short = row["side"] == -1
    near = edge(row)
    if row["model"] == "M1-D":
        assert short and abs(2 * row["mid"] - row["target"] - row["high"]) < 1e-10
        near = row["high"]
    scale = 1 if short else -1
    return [float(v) * scale for v in (*seq[:, 2 if short else 3], *seq[:, 4], near)]


def compute(dataset, cache):
    paths, models = {}, {}
    for rows, tickets, _, _ in dataset.values():
        actual = {v["event"]: v for v in tickets if not v["draw"]}
        for v in rows:
            k = v["event"]
            assert k not in paths
            arr = cache[m.rule.window(actual[k])][1]
            paths[k] = path(v, arr)
            models[k] = v["model"][-1]
    version, gates, _ = z.a.masks(paths)
    selected = {}
    for k, labels in gates.items():
        if models[k] == "D":
            assert "held" in labels
        selected[k] = (
            [tag for tag in ARMS if models[k] in tag] if "held" in labels else []
        )
    return version, selected, paths


def keys(dataset, selected=None):
    return {
        m.rule.window(t)
        for _, tickets, _, _ in dataset.values()
        for t in tickets
        if (not t["draw"] if selected is None else selected[t["event"]])
    }


def fetch(windows):
    from . import m1_five_fifteen as direct

    out = direct.load(
        [
            (None, {"symbol": s, "origin": a, "t": b}, None, None)
            for s, a, b in sorted(windows)
        ]
    )
    assert set(out) == windows
    return out


def screen(dataset, cache):
    version, selected, paths = compute(dataset, cache)
    h.save(
        ROOT / "okx60-observations.json.gz",
        {
            "version": version,
            "gates": selected,
            "paths": paths,
            "marks": w.checks(cache),
        },
    )
    return keys(dataset, selected) - set(cache)


def improves(scores, tag):
    candidate = scores[tag]
    base = scores["D"]["all"]
    return (
        candidate["pass"]
        and candidate["all"]["trades"] > base["trades"]
        and candidate["all"]["net"] > base["net"]
    )


def choose(scores):
    allowed = [k for k in CHOICES if improves(scores, k)]
    return min(allowed, key=lambda k: (-scores[k]["all"]["net"], k), default=None)


def restore(data, observed, cache):
    rows, tickets, book, fees = data
    keep = {r["event"]: r for r in rows if observed["gates"][r["event"]]}
    active = [t for t in tickets if t["event"] in keep]
    assert len(active) == len(keep) * 3 and all(t["matches"] == 2 for t in active)
    marks, grid = m.rule.market(book, active, fees, cache)
    for t in active:
        if not t["draw"]:
            row = keep[t["event"]]
            assert (
                path(row, cache[m.rule.window(t)][1]) == observed["paths"][row["event"]]
            )
    return (
        (list(keep.values()), active),
        marks,
        grid,
        {k: observed["paths"][k] for k in keep},
    )


def export(tag, groups, records, summary):
    """Scale actual admissions including their own unrounded native charges."""

    def utc(ms):
        return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()

    buf = io.StringIO()
    table = csv.writer(buf)
    table.writerow(
        [
            "区间",
            "纽约周",
            "合约",
            "模型",
            "方向",
            "恢复",
            "确认时间UTC",
            "确认价",
            "近沿",
            "中轴",
            "远沿",
            "止损",
            "报价UTC",
            "延迟报价",
            "账户状态",
            "入场盯市权益U",
            "持仓数量",
            "初始风险金额U",
            "中轴腿退出UTC",
            "远沿腿退出UTC",
            "毛盈亏U",
            "手续费U",
            "滑点U",
            "资金费成本U",
            "净盈亏U",
            "随机1净R",
            "随机2净R",
            "事件ID",
        ]
    )
    net = 0.0
    factor = 1.0
    for n, (rows, tickets) in groups.items():
        paid = records["accounts"][n][tag]["all"]
        direct = {t["event"]: t for t in paid["accepted"]}
        skipped = dict(paid["skips"])
        orders = {(v["event"], v["draw"]): v for v in tickets}
        pool = [x for x in rows if tag in records["gates"][x["event"]]]
        assert {v["event"] for v in pool} == set(direct) | skipped.keys()
        for v in sorted(pool, key=lambda v: (v["t"], -v["score"], v["event"])):
            k = v["event"]
            ticket = orders[k, 0]
            line = [
                n,
                v["week"],
                v["symbol"],
                v["model"],
                "多" if v["side"] == 1 else "空",
                int(v["recovery"]),
                utc(v["t"]),
                v["close"],
                edge(v),
                v["mid"],
                v["target"],
                v["stop"],
                utc(v["entry_time"]),
                v["entry"],
            ]
            if k in direct:
                adm = direct[k]
                line += [
                    "已成交",
                    *[adm[f] * factor for f in ("equity", "units", "risk")],
                ]
                legs = sorted(ticket["legs"], key=lambda t: t["key"])
                line.extend(utc(leg["exit_time"]) for leg in legs)
                impact = [
                    factor * adm["risk"] * sum(leg[f] for leg in legs) / 2
                    for f in ("gross", "fees", "friction", "funding", "net")
                ]
                assert abs(impact[-1] - adm["net"] * factor) < 1e-8
                line += impact
                net += impact[-1]
            else:
                line += [skipped[k]] + [""] * 10
            line += [orders[k, 1]["net_r"], orders[k, 2]["net_r"], k]
            assert len(line) == 28
            table.writerow(line)
        factor *= paid["end"] / c.CAPITAL
    assert abs(net - summary["all"]["net"]) < 1e-6
    out = ROOT / ("okx60-" + tag + ".csv")
    blob = buf.getvalue().encode("utf-8-sig")
    if out.exists():
        assert out.read_bytes() == blob
    else:
        out.write_bytes(blob)


def evaluate(dataset, observed, cache):
    base = w.feed.archived(z.a.ROOT, "okx60-accounts.json.gz")["record"]["accounts"]
    calc = r.scoped(w.evaluate, LABELS=ARMS)
    frames, curves, groups, periods, accounts = {}, {}, {}, {}, {}
    lock = None
    for phase, names in (
        ("first_year", NAMES[:2]),
        ("second_year", NAMES[2:4]),
        ("last_half", NAMES[4:]),
    ):
        part = {n: restore(dataset[n], observed, cache) for n in names}
        scores, stage, pack, nav = calc(
            part, (observed["version"], observed["gates"], None)
        )
        for n in names:
            assert stage["accounts"][n]["D"] == base[n]["held20"]
        if phase == "first_year":
            lock = choose(scores)
            h.save(
                ROOT / "okx60-selection.json.gz",
                {
                    "selected": lock,
                    "config": o.sha(ROOT / "config.json"),
                    "scores": scores,
                },
            )
        elif phase == "last_half":
            for data in scores.values():
                data["pass"] = w.half_pass(data)
        frames.update(part)
        groups.update(pack)
        accounts.update(stage["accounts"])
        curves.update(nav)
        periods[phase] = scores
    record = {"accounts": accounts, "gates": observed["gates"]}
    full = r.scoped(h.summarize, ARMS=ARMS)(NAMES, groups, accounts, curves)
    for tag, v in full.items():
        del v["pass"]
        export(tag, groups, record, v)
    assert (
        json.loads(gzip.decompress(c.pack(full["D"])))
        == json.loads((z.a.ROOT / "summary.json").read_text())["total"]["held20"]
    )
    stress = w.x.details(
        full, frames, {n: {"book": group[2]} for n, group in dataset.items()}, record
    )
    passed = lock is not None and all(
        improves(scores, lock) for scores in periods.values()
    )
    return {
        "total": full,
        "periods": periods,
        "selected": lock,
        "passed": passed,
        "exit_audit": stress,
    }, record


def settle(payload):
    import nautilus_trader
    import pandas as pd

    cfg = config()
    data, meta = inputs()
    assert meta["versions"] == [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]
    marks = {(s, i, j): (src, np.asarray(bars)) for s, i, j, src, bars in payload}
    obs = r.scoped(w.x.unpack, ROOT=ROOT)("okx60-observations.json.gz")
    assert set(marks) == keys(data, obs["gates"])
    assert {tuple(v) for v in obs["marks"] if tuple(v[:3]) in marks} <= set(
        map(tuple, w.checks(marks))
    )
    result, record = evaluate(data, obs, marks)
    h.save(
        ROOT / "okx60-accounts.json.gz", {"record": record, "marks": w.checks(marks)}
    )
    out = {
        **result,
        "receipts": meta["sources"],
        "checks": meta["checks"],
        "versions": meta["versions"],
        "vectorbt": obs["version"],
        "parent": cfg["parent_hash"],
        "risk": cfg["risk"],
        "costs": cfg["costs"],
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx60-*"))]
        },
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path,
                [
                    __file__,
                    z.__file__,
                    z.a.__file__,
                    w.__file__,
                    m.__file__,
                    m.rule.__file__,
                    c.__file__,
                    h.__file__,
                    w.x.__file__,
                ],
            )
        },
        "code": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "training_eligible": False,
        "production_eligible": False,
    }
    path0 = ROOT / "summary.json"
    out = json.loads(gzip.decompress(c.pack(out)))
    if path0.exists():
        saved = json.loads(path0.read_text())
        assert all(
            saved[k] == v for k, v in out.items() if k not in ("code", "created_utc")
        )
    else:
        path0.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def pay(dataset, cache):
    obs = r.scoped(w.x.unpack, ROOT=ROOT)("okx60-observations.json.gz")
    selected = keys(dataset, obs["gates"])
    payload = [
        [s, int(i), int(j), src, v.tolist()]
        for (s, i, j), (src, v) in sorted(cache.items())
        if (s, i, j) in selected
    ]
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "settle"],
        input=c.pack(payload),
        check=True,
    )


def run():
    dataset, _ = inputs()
    real = fetch(keys(dataset))
    missing = screen(dataset, real)
    pay(dataset, {**real, **fetch(missing)})


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        run()

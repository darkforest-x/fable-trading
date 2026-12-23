"""Compare signed M1 additions using only paid V4.2 orders and causal M5 prices.

A/B/C use the original single-side H1 range from the desk M15 packets. D keeps
the locked research-only upper recovery. No new matching or account changes.
"""

from __future__ import annotations

import json

from . import m1_five_fifteen as direct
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
        or not direct.valid(seq, t - o.QUARTER, t)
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

"""Measure trend dependence of archived M1-D shorts on OKX swaps.

Only closed 1Dutc bars preceding a month enter its trend classification.
Subsequent realized returns are labels. Never allocate, tune or trade here.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import m1_four_backward as z
from . import m1d_turnover_input as feed

x, f, b, o = z.x, z.f, z.b, z.o
ROOT = x.ROOT.parent / "exp-spike-m1d-regime-okx82-20261223-v1"
CORE = ("BTC-USDT-SWAP", "ETH-USDT-SWAP")
DAY = 86400000


def fetch(cfg):
    client = f.mk.w.d.audit.base.History()
    names = sorted(set(f.w.feed.config()["old"] + f.config()["extra"]))

    def pull(s):
        bounds = cfg["market_dates" if s in CORE else "other_dates"]
        return s, feed.history(client, s, "1Dutc", *map(o.millis, bounds))

    with ThreadPoolExecutor(5) as pool:
        return dict(pool.map(pull, names))


def classify(prior):
    """Use only trailing 220 daily closes before 00:00 UTC on the first."""
    if len(prior) < 220:
        return "unknown"
    current = np.mean(prior[-200:])
    earlier = np.mean(prior[-220:-20])
    if prior[-1] > current > earlier:
        return "up"
    if prior[-1] < current < earlier:
        return "down"
    return "transition"


def months(rows):
    """Return ex ante trend and ex post close-to-close return, independently."""
    t = np.array([int(v[0]) for v in rows])
    assert all(v[8] == "1" for v in rows)
    assert np.all(np.diff(t) == DAY) and np.all(t % DAY == 0)
    price = np.array([float(v[4]) for v in rows])
    assert np.isfinite(price).all() and min(price) > 0
    date = pd.to_datetime(t, unit="ms", utc=True)
    out = {}
    for i in np.flatnonzero(date.day == 1):
        start = date[i]
        j = i + start.days_in_month
        change = price[j - 1] / price[i - 1] - 1 if i and j <= len(t) else None
        label = (
            "unknown"
            if change is None
            else "down"
            if change < 0
            else "up"
            if change > 0
            else "flat"
        )
        out[start.strftime("%Y-%m")] = {
            "trend": classify(price[:i]),
            "realized": label,
            "change": change,
        }
    return out


def same_month(month, controls):
    group = [v for m, v in controls if m == month]
    return len(group), float(np.mean(group)) if group else None


def utc_month(ms):
    return pd.Timestamp(ms, unit="ms", tz="UTC").strftime("%Y-%m")


def validate(cfg):
    for root in (x.ROOT, z.ROOT):
        path = root / "summary.json"
        assert o.sha(path) == cfg["parents"][root.name]
        assert all(
            o.sha(root / name) == digest
            for name, digest in json.loads(path.read_text())["files"].items()
        )
    q, prior = z.config()
    assert all(
        cfg[k] == q[k] for k in ("costs", "controls", "risk", "seed", "bootstrap_draws")
    )
    return q, prior


def records(data, calendar, q, prior):
    """Reconcile paid two-leg receipts, random quotes and original seat assignments."""
    facts = {
        suffix: f.read(f"okx82-{suffix}-records.json.gz")["features"]
        for suffix in ("expanded", "development")
    }
    books = {}
    for tag in q["entries"]:
        with (x.ROOT / f"okx82-{tag}-common.csv").open(encoding="utf-8-sig") as fh:
            books[tag] = {
                r["事件ID"]: r for r in csv.DictReader(fh) if r["模型"] == "M1-D"
            }
    output = []
    old = set(f.w.feed.config()["old"])
    for n in f.NAMES:
        recent = n in f.HALVES
        root, size, features = (
            (x.ROOT, 82, facts["expanded"])
            if recent
            else (z.ROOT, 26, facts["development"])
        )
        rows, tickets = data[n][:2]
        with gzip.open(root / f"okx{size}-{n}-legs.json.gz") as fh:
            legs = {(p, e, k, d): a for p, e, k, d, a in json.load(fh)["main"]}
        ts = {(t["event"], t["draw"]): t for t in tickets}
        for v in rows:
            if v["model"] != "M1-D":
                continue
            k, s = v["event"], v["symbol"]
            t = ts[k, 0]
            assert t["time"] == v["entry_time"] and t["side"] == -1
            month = utc_month(t["time"])
            state = {}
            for col in ("trend", "realized"):
                for key, name in zip(("btc", "eth", "own"), (*CORE, s)):
                    state[f"{key}_{col}"] = (
                        calendar[name].get(month, {}).get(col, "unknown")
                    )
                btc, eth = state[f"btc_{col}"], state[f"eth_{col}"]
                state[f"both_{col}"] = btc if btc == eth else "mixed"
            for tag, policy in q["entries"].items():
                if not b.qualifies(v, features[k], policy):
                    continue
                w, p, e = q["plans"][tag]["common"]["D"]
                values = {}
                for d in range(1 + t["matches"]):
                    a = ts[k, d]
                    assert a["symbol"] == s and a["side"] == -1
                    mid, far = legs[p, e, k, d]
                    assert mid["key"].endswith("/0") and far["key"].endswith("/1")
                    values[d] = (
                        utc_month(a["time"]),
                        w * mid["net"] + (1 - w) * far["net"],
                    )
                net = values.pop(0)[1]
                count, null = same_month(month, values.values())
                pnl = gross = None
                if recent:
                    r = books[tag].pop(k)
                    assert r["合约"] == s and r["报价UTC"][:7] == month
                    for d, (_, ctrl) in values.items():
                        assert abs(ctrl - float(r[f"随机{d}净R"])) < 1e-7
                    if r["账户状态"] == "已成交":
                        pnl, gross = float(r["净盈亏U"]), float(r["毛盈亏U"])
                        assert abs(net * float(r["初始风险U"]) - pnl) < 1e-6
                output.append(
                    dict(
                        path=tag,
                        universe=size,
                        period=n,
                        month=month,
                        week=v["week"],
                        symbol=s,
                        original26=s in old,
                        **state,
                        net_r=net,
                        paired=count,
                        random_r=null,
                        net_u=pnl,
                        gross_u=gross,
                        event=k,
                    )
                )
    assert not any(books.values())
    frame = pd.DataFrame(output)
    assert not frame.duplicated(["path", "event"]).any()
    for tag in books:
        paid = frame[(frame.path == tag) & frame.net_u.notna()]
        original = prior["periods"]["annual"][tag]["common"]["models"]["D"]
        assert (
            len(paid) == original["trades"]
            and abs(paid.net_u.sum() - original["net"]) < 1e-6
        )
    return frame


def describe(g, cfg):
    """Paired mean in R with NY signal weeks as the sampling units."""
    a = g.net_r
    sub = g[g.random_r.notna()]
    diff = sub.net_r - sub.random_r
    blocks = diff.groupby(sub.week).agg(["sum", "size"]).to_numpy()
    lo = hi = None
    if len(blocks) > 1:
        rng = np.random.default_rng(cfg["seed"])
        draws = rng.integers(len(blocks), size=(cfg["bootstrap_draws"], len(blocks)))
        total, n = blocks[draws].sum(axis=1).T
        lo, hi = np.quantile(total / n, [0.025, 0.975])
    return {
        "n": len(g),
        "wins": int((a > 0).sum()),
        "win_rate": (a > 0).mean(),
        "net_r": a.sum(),
        "avg_r": a.mean(),
        "gross_u": g.gross_u.sum(min_count=1),
        "net_u": g.net_u.sum(min_count=1),
        "matched": len(sub),
        "matched_weeks": len(blocks),
        "paired_actual_r": sub.net_r.mean(),
        "paired_random_r": sub.random_r.mean(),
        "delta_r": diff.mean(),
        "low": lo,
        "high": hi,
    }


def compare(frame, cfg):
    out = []
    for (tag, size), group in frame.groupby(["path", "universe"]):
        sets = {"signals": group, "original26": group[group.original26]}
        if size == 82:
            sets["funded"] = group[group.net_u.notna()]
        for name, coin in zip(("BTC", "ETH"), CORE):
            sets[name] = group[group.symbol == coin]
        for label, subset in sets.items():
            cols = (
                ["own_trend", "own_realized"]
                if label in ("BTC", "ETH")
                else [
                    "both_trend",
                    "both_realized",
                    "btc_trend",
                    "eth_trend",
                    "own_trend",
                    "own_realized",
                    "period",
                    "month",
                ]
            )
            if label == "funded":
                cols.append("symbol")
            groups = [("all", "all", subset)] if len(subset) else []
            groups.extend(
                (col, key, g) for col in cols for key, g in subset.groupby(col)
            )
            for col, key, g in groups:
                metrics = describe(g, cfg)
                if label != "funded":
                    metrics["net_u"] = metrics["gross_u"] = None
                out.append(
                    dict(
                        path=tag,
                        universe=size,
                        sample=label,
                        dimension=col,
                        group=key,
                        **metrics,
                    )
                )
    return pd.DataFrame(out)


def save(name, df):
    path = ROOT / f"okx82-{name}.csv"
    raw = df.to_csv(index=False, float_format="%.10g").encode("utf-8-sig")
    if path.exists():
        assert path.read_bytes() == raw
    else:
        path.write_bytes(raw)
    return path


def run(bars=None, data=None):
    cfg = json.loads((ROOT / "config.json").read_text())
    q, prior = validate(cfg)
    if data is None:
        data = {**z.inputs(q)[0], **x.u.source(q["entries"])[0]}
    if bars is None:
        bars = fetch(cfg)
    assert set(bars) == set(f.w.feed.config()["old"] + f.config()["extra"])
    meta, calendar = {}, {}
    for s, rows in sorted(bars.items()):
        assert int(rows[-1][0]) + DAY == o.millis(
            cfg["market_dates" if s in CORE else "other_dates"][1]
        )
        meta[s] = {
            "start": int(rows[0][0]),
            "end": int(rows[-1][0]),
            "count": len(rows),
            "sha256": hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
        }
        calendar[s] = months(rows)
    assert list(calendar[CORE[0]]) == list(calendar[CORE[1]])
    phases = pd.DataFrame(
        [
            dict(
                month=m,
                **{
                    name + "_" + k: calendar[s][m][k]
                    for s, name in zip(CORE, ("btc", "eth"))
                    for k in ("trend", "change")
                },
            )
            for m in calendar[CORE[0]]
        ]
    )
    frame = records(data, calendar, q, prior)
    stats = compare(frame, cfg)
    files = [
        ROOT / "config.json",
        save("phases", phases),
        save("attribution", frame),
        save("groups", stats),
    ]
    summary = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "parents": cfg["parents"],
        "daily_inputs": meta,
        "versions": [np.__version__, pd.__version__],
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path,
                (
                    __file__,
                    feed.__file__,
                    z.__file__,
                    x.__file__,
                    b.__file__,
                    f.__file__,
                    x.u.__file__,
                ),
            )
        },
        "files": {p.name: o.sha(p) for p in files},
        "training_eligible": False,
        "production_eligible": False,
    }
    path = ROOT / "summary.json"
    if path.exists():
        saved = json.loads(path.read_text())
        summary["code"] = saved["code"]
        assert summary == saved
    else:
        path.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    return phases, frame, stats


if __name__ == "__main__":
    run()

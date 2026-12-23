"""Six-stage, two-swap attribution of the frozen common M1 exit.

Use original native parent order generators and Nautilus fills exactly once.
Funding is a separate cash flow. Keep full-history results before funding
distinct from the fully priced continuous account. No fitted parameters.
"""

from __future__ import annotations

import gzip
import io
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import m1_six_inputs as si

x, o, c, f, ROOT, CORE = si.x, si.o, si.c, si.f, si.ROOT, si.CORE
MODULE = "yoyo.research_workspace.spike_goal.m1_six"
NAMES = dict(
    zip(
        (*si.PHASES, "unknown", "all"),
        (
            "强势上涨",
            "上涨回调",
            "高位震荡",
            "强势下跌",
            "下跌反弹",
            "低位震荡",
            "未分期",
            "合计",
        ),
    )
)
KEYS = ("gross", "fees", "friction", "funding", "net")
BASE = "before_funding"
PAID = "fully_charged"


def instant(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()


def cutoff(paid):
    """Earliest start of the uninterrupted joint funding history."""
    valid = set.intersection(
        *({t // si.STEP * si.STEP for t, _ in paid[s]} for s in CORE)
    )
    assert si.END in valid
    a = si.END
    while a - si.STEP in valid:
        a -= si.STEP
    return max(a, si.LEFT + 289 * o.FIVE)


def funding_window(paid, rows):
    """No assumed payments. A missing slot can be bridged only outside every possible position."""
    start = o.millis("2022-01-16") + 2 * si.STEP
    missing = {}
    for symbol in CORE:
        slots = {t // si.STEP * si.STEP for t, _ in paid[symbol]}
        missing[symbol] = sorted(set(range(start, si.END + 1, si.STEP)) - slots)
        if any(
            v["symbol"] == symbol and v["entry_time"] <= stamp <= v["expires"]
            for v in rows
            for stamp in missing[symbol]
        ):
            return cutoff(paid), missing
    return start, missing


def locked_candidates(rows, grid, arrays, start, q):
    rng = np.random.default_rng(q["seed"])
    events = sorted(
        [v for v in rows if v["admitted"]],
        key=lambda r: (r["t"], -r["score"], r["event"]),
    )
    orders = []
    for s in CORE:
        df = pd.DataFrame(arrays[s], columns=["open", "high", "low", "close"])
        for priced in (False, True):
            group = [
                v for v in events if v["symbol"] == s and (v["t"] >= start) == priced
            ]
            if not group:
                continue
            offset = int(grid.searchsorted(start)) - 289 if priced else 0
            assert offset >= 0
            parents, _ = c.orders(group, df.iloc[offset:], grid[offset:], rng)
            for p in parents.values():
                p["i"] += offset
                p["end_i"] += offset
                assert not priced or p["time"] >= start
                orders.append(p)
    assert len(events) == sum(not t["draw"] for t in orders)
    return orders


def receipts(orders, grid, arrays, terms):
    """Compression drops only bars outside all complete ticket horizons."""
    weight, protect, extension = terms
    results = [{}, {}]
    for s in CORE:
        subset = [t for t in orders if t["symbol"] == s]
        if not subset:
            continue
        keep = np.zeros(len(grid), dtype=bool)
        for t in subset:
            keep[t["i"] : t["end_i"] + 1] = True
        ix = np.flatnonzero(keep)
        scale = 1e7 / 4096 if s == CORE[0] else 1
        # Price fills and commissions only. Attach timestamped payments after matching.
        job = (s, 7, scale, subset, ix, grid[ix], arrays[s][ix], np.zeros(len(ix)))
        for rows, table in zip(x.u.settle((job, protect, [extension])), results):
            for p, e, k, d, legs in rows:
                assert (p, e) == (protect, extension) and (k, d) not in table
                for leg, w in zip(legs, (weight, 1 - weight)):
                    assert (
                        abs(leg["gross"] - leg["fees"] - leg["friction"] - leg["net"])
                        < 1e-7
                    )
                    leg["weight"] = w
                table[k, d] = legs
    assert len(results[0]) == len(orders)
    return results


def cashflows(orders, legs, streams, start, charged):
    """Debit actual funding on (entry, exit], including late exchange prints."""
    out = []
    for t in orders:
        if charged and t["time"] < start:
            continue
        pair = []
        for v in legs[t["event"], t["draw"]]:
            cost = 0.0
            if charged:
                stamps, amounts, _ = streams[t["symbol"]]
                a, h = stamps.searchsorted([t["time"], v["exit_time"]], side="right")
                cost = t["side"] * float(amounts[a:h].sum()) / t["risk"]
            pair.append(dict(v, funding=cost, net=v["net"] - cost))
        net = sum(v["net"] * v["weight"] for v in pair)
        out.append(dict(t, legs=pair, net_r=net, last=max(v["j"] for v in pair)))
    return out


def contribution(t, a, market):
    """Mark admitted size only. All entry, sizing and exit decisions come from the parent book."""
    prices, rates = market[t["symbol"]]
    i = t["i"]
    delta = np.zeros(t["last"] - i + 1)
    for leg in t["legs"]:
        j = leg["j"]
        bars = prices[i:j]
        cash = np.cumsum(bars * rates[i:j]) - prices[i] * rates[i]
        marks = (
            a["units"]
            * leg["weight"]
            * (t["side"] * (bars - t["price"] - cash) - (c.TAKER + c.SLIP) * t["price"])
        )
        delta[: j - i + 1] += np.diff(
            np.r_[0.0, marks, a["risk"] * leg["net"] * leg["weight"]]
        )
    assert abs(sum(delta) - a["net"]) < 1e-7
    return i, delta


def risk_metrics(values):
    wins = values[values > 0]
    losses = values[values < 0]
    return {
        "wins": len(wins),
        "win_rate": len(wins) / len(values) if len(values) else None,
        "payoff": float(wins.mean() / -losses.mean())
        if len(wins) and len(losses)
        else None,
    }


def breakout(group, changes, grid):
    """A slice starts at 1000 plus its cumulative marked contribution, with original sizes."""
    pnl = np.array([r["net"] for r in group])
    result = {"trades": len(group), **risk_metrics(pnl)}
    for key in KEYS:
        result[key] = sum(r[key] for r in group)
    delta = np.zeros(len(grid))
    for r in group:
        i, v = changes[r["event"]]
        delta[i : i + len(v)] += v
    curve = c.CAPITAL + np.cumsum(delta)
    dd, peak, trough = c.drawdown(curve)
    assert abs(curve[-1] - c.CAPITAL - result["net"]) < 1e-6
    result.update(
        max_dd=dd if group else None,
        peak=instant(grid[peak]) if dd else None,
        trough=instant(grid[trough]) if dd else None,
    )
    for label in ("control", "same_stage"):
        pairs = [(r["net_r"], r[label]) for r in group if r[label] is not None]
        result[label + "_n"] = len(pairs)
        for name, vals in zip(
            ("real_r", "null_r", "diff_r"),
            ([a for a, _ in pairs], [b for _, b in pairs], [a - b for a, b in pairs]),
        ):
            result[label + "_" + name] = float(np.mean(vals)) if vals else None
    return result, curve


def mean_or_none(items):
    items = list(items)
    return float(np.mean(items)) if items else None


def book(name, scope, events, tickets, market, grid, states, alt):
    """Reconcile every group to the same marked account, never sum separate runs."""
    all_t = {
        (t["event"], t["draw"]): t
        for t in tickets
        if scope == "shared" or t["symbol"] == scope
    }
    chosen = [t for (k, d), t in all_t.items() if not d]
    account = x.alloc.allocate(chosen, market, grid, sample_at=slice(None))
    curve = account.pop("sampled_equity")
    alt_t = [alt.get((p["event"], 0), p) for p in chosen]
    stress = [v if v["net_r"] < t["net_r"] else t for v, t in zip(alt_t, chosen)]
    alternative = (
        x.alloc.allocate(stress, market, grid)
        if any(v is not t for v, t in zip(stress, chosen))
        else account
    )
    matched = {p["event"] for p in chosen if p["matches"] == 2}
    controls = {}
    for draw in (0, 1, 2):
        sample = [all_t[k, draw] for k in sorted(matched)]
        tests = x.alloc.allocate(sample, market, grid)
        controls[draw] = {key: tests[key] for key in ("trades", "end", "win", "max_dd")}
    records, changes = [], {}
    for a in account["accepted"]:
        k = a["event"]
        r = events[k]
        t = all_t[k, 0]
        controls_r = [all_t[k, d] for d in range(1, t["matches"] + 1)]
        same = [
            v
            for v in controls_r
            if states[t["symbol"]].get((v["time"] - o.FIVE) // si.DAY * si.DAY)
            == r["stage"]
        ]
        values = {
            key: a["risk"] * sum(v["weight"] * v[key] for v in t["legs"])
            for key in KEYS
        }
        assert abs(values["net"] - a["net"]) < 1e-7
        changes[k] = contribution(t, a, market)
        records.append(
            dict(
                path=name,
                account=scope,
                symbol=t["symbol"],
                model=t["model"],
                stage=r["stage"],
                week=r["week"],
                signal=instant(r["t"]),
                entry=instant(t["time"]),
                exit=instant(max(v["exit_time"] for v in t["legs"])),
                risk=a["risk"],
                units=a["units"],
                net_r=t["net_r"],
                **values,
                control=mean_or_none(v["net_r"] for v in controls_r),
                same_stage=mean_or_none(v["net_r"] for v in same),
                event=k,
            )
        )
    scores = []
    for m in ("all", "M1-A", "M1-B", "M1-C", "M1-D"):
        for stage in ("all", *si.PHASES, "unknown"):

            def include(r, model=m, state=stage):
                return (model == "all" or r["model"] == model) and (
                    state == "all" or r["stage"] == state
                )

            group = [r for r in records if include(r)]
            stats, marks = breakout(group, changes, grid)
            if m == "all" and stage == "all":
                assert np.allclose(curve, marks, rtol=0, atol=1e-7)
                assert abs(stats["max_dd"] - account["max_dd"]) < 1e-9
            scores.append(
                dict(
                    path=name,
                    account=scope,
                    model=m,
                    stage=stage,
                    signals=sum(include(events[p["event"]]) for p in chosen),
                    **stats,
                )
            )
    account.pop("accepted")
    account.update(
        control_books=controls,
        adverse_end=alternative["end"],
        alternate_drawdown=alternative["max_dd"],
    )
    return scores, records, account


def evaluate(payload):
    arrays = {s: payload[s][:, 1:5] for s in CORE}
    grid = payload[CORE[0]][:, 0].astype("int64") + o.FIVE
    assert np.array_equal(grid, payload[CORE[1]][:, 0] + o.FIVE)
    inputs = json.loads(str(payload["info"]))
    rows, paid, states = inputs["rows"], inputs["paid"], inputs["states"]
    states = {s: {int(k): v for k, v in d.items()} for s, d in states.items()}
    cfg = si.config()
    assert len(set(map(tuple, cfg["plan"].values()))) == 1
    start, missing = funding_window(paid, rows)
    events = {v["event"]: v for v in rows if v["admitted"]}
    orders = locked_candidates(rows, grid, arrays, start, cfg)
    unpriced = {
        (p["event"], p["draw"])
        for p in orders
        if p["time"] >= start
        and any(
            p["time"] <= stamp <= grid[p["end_i"]] for stamp in missing[p["symbol"]]
        )
    }
    assert all(d > 0 for _, d in unpriced)
    main, alternative = receipts(orders, grid, arrays, cfg["plan"]["A"])
    streams = {s: f.mk.h.cash_marks(paid[s], grid, arrays[s][:, 3]) for s in CORE}
    summary = {}
    metrics, details = [], []
    tickets = {}
    for name in (PAID, BASE):
        charged = name == PAID
        sample = [t for t in orders if not charged or events[t["event"]]["t"] >= start]
        if charged and unpriced:
            removed = {k for k, d in unpriced}
            sample = [
                dict(t, matches=0) if t["event"] in removed else t
                for t in sample
                if not t["draw"] or t["event"] not in removed
            ]
        market = {
            s: (a[:, 3], streams[s][2] if charged else np.zeros(len(grid)))
            for s, a in arrays.items()
        }
        filled = cashflows(sample, main, streams, start, charged)
        assert len(filled) == len(sample)
        adverse = cashflows(
            [v for v in sample if (v["event"], v["draw"]) in alternative],
            alternative,
            streams,
            start,
            charged,
        )
        alt = {(p["event"], p["draw"]): p for p in adverse}
        summary[name] = {}
        tickets[name] = filled
        for key in ("shared", *CORE):
            m, r, a = book(name, key, events, filled, market, grid, states, alt)
            metrics.extend(m)
            details.extend(r)
            summary[name][key] = a
    return {
        "start": instant(start),
        "unpriced_slots": missing,
        "excluded_control_clocks": sorted(unpriced),
        "versions": si.b.engines(),
        "ledgers": summary,
        "metrics": metrics,
        "trades": details,
        "receipts": tickets,
        "alternative": list(alternative.values()),
    }


def overlap(rows, books):
    """Only compare previously admitted entries, ignoring artificial account end dates."""
    prior = {
        v["event"]: v
        for packet in books.values()
        for v in packet[0]
        if v["symbol"] in CORE
    }
    now = {v["event"]: v for v in rows}
    assert set(prior) <= set(now)
    keys = ["t", "entry_time", "entry", "levels", "score", "side", "model"]
    assert all(all(v[k] == now[e][k] for k in keys) for e, v in prior.items())
    return {
        "overlap": len(prior),
        "fields": keys,
        "administrative_expiry_diffs": [
            k for k, v in prior.items() if v["expires"] != now[k]["expires"]
        ],
    }


def frequency_audit(cache, daily):
    checks = {}
    for s in CORE:
        a = cache[s, "5m"][0]
        days = np.asarray([r[:5] for r in daily[s]], float)
        ag = si.d.traded_bars(a, 288)
        assert np.array_equal(ag[:, 4], days[:, 4])
        diffs = ag[(ag[:, :5] != days).any(axis=1), 0]
        checks[s] = {"day_ohlc": [instant(t) for t in diffs]}
        for k, stride in [("1H", 12), ("4H", 48)]:
            native = cache[s, k][0]
            checks[s][k + "_close"] = [
                instant(t)
                for t in native[native[:, 4] != a[stride - 1 :: stride, 4], 0]
            ]
    return checks


def build(data, signals, recovery, ranks, prior):
    cache, meta, paid, daily = data
    rows, review = signals
    more, aux = recovery
    joined = sorted(rows + more, key=lambda v: (v["t"], v["event"]))
    assert len(joined) == len({v["event"] for v in joined})
    weeks, proof = ranks
    selected, count = si.admissions(joined, cache, daily, weeks)
    pin = overlap(selected, prior)
    all_states = {s: si.labels(daily[s]) for s in CORE}
    doc = {
        "meta": meta,
        "paid": paid,
        "scan": review,
        "recoveries": aux,
        "phase_days": count,
        "ranks": proof,
        "alignment": pin,
        "cross_checks": frequency_audit(cache, daily),
        "rows": selected,
        "states": all_states,
    }
    return doc


def settle(data, doc):
    buf = io.BytesIO()
    np.savez(
        buf,
        info=np.array(json.dumps({k: doc[k] for k in ("rows", "paid", "states")})),
        **{s: data[0][s, "5m"][0][:, :5] for s in CORE},
    )
    raw = subprocess.check_output(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "evaluate"],
        input=buf.getvalue(),
    )
    return json.loads(gzip.decompress(raw))


def export(doc, result):
    from . import m1_six_ranks as ranks

    paths = [ROOT / "config.json"]

    def save(name, content):
        path = ROOT / ("okx2-" + name)
        if path.exists():
            assert path.read_bytes() == content
        else:
            path.write_bytes(content)
        paths.append(path)

    save("signal-audit.json.gz", c.pack(doc))
    save(
        "execution.json.gz",
        c.pack({k: result[k] for k in ("receipts", "alternative", "ledgers")}),
    )

    def emit(name, rows):
        raw = (
            pd.DataFrame(rows)
            .to_csv(index=False, float_format="%.10g")
            .encode("utf-8-sig")
        )
        save(name + ".csv", raw)

    emit("groups", result["metrics"])
    emit("trades", result["trades"])
    emit(
        "signals",
        [
            {
                k: v[k]
                for k in (
                    "event",
                    "symbol",
                    "model",
                    "week",
                    "stage",
                    "t",
                    "entry_time",
                    "entry",
                    "score",
                    "prev_rank",
                    "gate",
                    "admitted",
                )
            }
            for v in doc["rows"]
        ],
    )

    def num(t, fmt):
        return "" if t is None else format(t, fmt)

    for mode, filename in [(PAID, "net"), (BASE, "before-funding")]:
        view = []
        for v in result["metrics"]:
            if v["path"] != mode:
                continue
            view.append(
                {
                    "账户": "两币共用"
                    if v["account"] == "shared"
                    else v["account"].split("-")[0] + " 单币",
                    "模型": v["model"] if v["model"] != "all" else "全部",
                    "入场行情": NAMES[v["stage"]],
                    "信号": v["signals"],
                    "成交": v["trades"],
                    "盈利单": v["wins"],
                    "胜率": num(v["win_rate"], ".2%"),
                    "盈亏比": num(v["payoff"], ".2f"),
                    "净收益 U" if mode == PAID else "未计资金费的盈亏 U": num(
                        v["net"], "+.2f"
                    )
                    if v["trades"]
                    else "",
                    "最大回撤": num(v["max_dd"], ".2%"),
                    "毛收益 U": num(v["gross"], ".2f"),
                    "交易费 U": num(v["fees"], ".2f"),
                    "滑点 U": num(v["friction"], ".2f"),
                    "资金费成本 U": num(v["funding"], ".3f") if mode == PAID else "",
                    "匹配数": v["control_n"],
                    "配对策略均值 R": num(v["control_real_r"], ".3f"),
                    "随机对照均值 R": num(v["control_null_r"], ".3f"),
                    "配对差值 R": num(v["control_diff_r"], ".3f"),
                    "同阶段匹配数": v["same_stage_n"],
                    "同阶段差值 R": num(v["same_stage_diff_r"], ".3f"),
                }
            )
        emit(filename, view)
    modules = (si, ranks, x, x.u, x.alloc, c, si.b, si.d, si.regime, f.r, f.h, f.r.cap)
    meta = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "created": datetime.now(timezone.utc).isoformat(),
        "engine": result["versions"],
        "parents": si.config()["parents"],
        "charged_from": result["start"],
        "unpriced_slots": result["unpriced_slots"],
        "excluded_control_clocks": result["excluded_control_clocks"],
        "through_exclusive": instant(si.END),
        "labels": "All timestamps UTC except NY week labels. The paid slice has all actual prints. Before-funding results never estimate missing payments. Per-state denominators use the full book starting capital. P/L and drawdowns use marked admission sizes. Single coin runs are separate capital paths.",
        "files": {p.name: o.sha(p) for p in paths},
        "sources": {
            p.name: o.sha(p)
            for p in [Path(__file__), *(Path(v.__file__) for v in modules)]
        },
        "training_eligible": False,
        "production_eligible": False,
        "alignment": doc["alignment"],
        "cross_checks": doc["cross_checks"],
        "days": doc["phase_days"],
        "counts": {s: doc["meta"][s]["5m"][0] for s in CORE},
        "overall": [
            v for v in result["metrics"] if v["stage"] == "all" and v["model"] == "all"
        ],
    }
    path = ROOT / "summary.json"
    if path.exists():
        prev = json.loads(path.read_text())
        assert all(
            v == prev[k] for k, v in meta.items() if k not in ("created", "code")
        )
    else:
        path.write_text(json.dumps(meta, indent=2, allow_nan=False) + "\n")


def main():
    from . import m1_six_ranks as ranks

    si.config()
    if (ROOT / "summary.json").exists():
        result = json.loads((ROOT / "summary.json").read_text())
        assert all(o.sha(ROOT / k) == v for k, v in result["files"].items())
        print(result["overall"])
        return
    data = si.inputs()
    old = {
        **si.z.inputs(si.z.config()[0])[0],
        **x.u.source(x.u.config()[0]["entries"])[0],
    }
    doc = build(data, si.scan(data[0]), si.recoveries(data[0]), ranks.weeks(), old)
    export(doc, settle(data, doc))


if __name__ == "__main__":
    if sys.argv[1:] == ["evaluate"]:
        raw = np.load(io.BytesIO(sys.stdin.buffer.read()), allow_pickle=False)
        result = evaluate(raw)
        sys.stdout.buffer.write(c.pack(result))
    else:
        main()

"""One shared funded M1 book. Use the original Nautilus receipts, not summed returns.

Run the isolated VectorBT categorical scan on features at the first executable
M15 close. Lock rules on the old universe before the last year's orders enter
the selection function. Treat the wider year only as retrospective transfer.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import platform
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import m1_four_feed as f

c, h, o, w, prior = f.c, f.h, f.o, f.w, f.prior
rule = f.family.m.rule
ROOT = f.ROOT
MODULE = "yoyo.research_workspace.spike_goal.m1_four_book"
MODELS = "ABCD"
KEYS = ("all", "matched", "random1", "random2")
RULES = (
    "all",
    "room",
    "reject",
    "edge_room",
    "held_room",
    "up",
    "top",
    "liquid",
    "room_liquid",
    "edge_liquid",
    "hold_liquid",
    "m5",
    "h1",
    "h4",
    "m5_h1",
    "m5_h4",
    "h1_h4",
    "m5_h1_h4",
    "room_h1",
    "room_h4",
    "room_m5",
    "rejected_h1",
    "rejected_m5",
    "rejected_h4",
    "edge_top",
    "edge_up",
    "sweep",
    "normal",
    "recovery",
)


def gates(room, edge, held, up, top, m5, h1, h4, sweep, recovery, k):
    """One fixed admission policy per run, broadcast against the signed native events."""
    liquid = up | top
    return (
        room | ~room,
        room,
        edge,
        room & edge,
        room & held,
        up,
        top,
        liquid,
        room & liquid,
        room & edge & liquid,
        room & held & liquid,
        m5,
        h1,
        h4,
        m5 & h1,
        m5 & h4,
        h1 & h4,
        m5 & h1 & h4,
        room & h1,
        room & h4,
        room & m5,
        edge & h1,
        edge & m5,
        edge & h4,
        room & edge & top,
        room & edge & up,
        sweep,
        ~recovery,
        recovery,
    )[k]


def mask(records):
    script = """
import json,sys,vectorbt as vbt,numpy as np
from yoyo.research_workspace.spike_goal.m1_four_book import gates,RULES
arr=np.asarray(json.load(sys.stdin),dtype=bool)
factory=vbt.IndicatorFactory(input_names=["x"+str(i) for i in range(arr.shape[1])],param_names=["choice"],output_names=["admit"])
out=factory.from_apply_func(gates).run(*arr.T,list(range(len(RULES)))).admit
print(json.dumps([vbt.__version__,out.to_numpy().tolist()]))
"""
    matrix = [v["bits"] for v in records.values()]
    version, chosen = json.loads(
        subprocess.check_output(
            [str(Path.home() / ".local/bin/vectorbt-python"), "-c", script],
            input=json.dumps(matrix).encode(),
        )
    )
    assert len(chosen) == len(records)
    for z, bits in zip(records.values(), chosen):
        vals = np.asarray(z["bits"], dtype=bool)
        assert bits == [bool(gates(*vals, j)) for j in range(len(RULES))]
        z["rules"] = [key for key, on in zip(RULES, bits) if on]
    return version


def feature(row, prices, weeks):
    """Last completed 5m, 15m, hour and 4h, and the two full UTC weeks preceding the NY label."""
    sym, t, side = row["symbol"], row["t"], row["side"]
    assert side == (1 if row["model"][-1] in "AC" else -1)
    assert (
        row["entry_time"] == t + o.FIVE and t % o.QUARTER == 0 and row["plan_time"] < t
    )
    start = (t // (48 * o.FIVE) - 2) * 48 * o.FIVE
    i, j = prices[:, 0].searchsorted([start, t])
    x = prices[i:j]
    assert np.array_equal(x[:, 0], np.arange(start, t, o.FIVE))
    assert x[-1, 4] == row["close"]

    def aligned(width):
        end = (t // width * width - start) // o.FIVE
        return side * (x[end - 1, 4] - x[end - width // o.FIVE, 1]) > 0

    digits = 10 if sym in ("SHIB-USDT-SWAP", "PEPE-USDT-SWAP") else 7
    near = row.get("high") if row["model"] == "M1-D" and row["recovery"] else None
    if near is None:
        near = round(2 * row["mid"] - row["target"], digits)
    touch = side * (x[-3:, 3 if side == 1 else 2] - near) <= 0
    inside = side * (x[-3:, 4] - near) > 0
    room = side * (row["target"] - row["close"]) >= side * (row["close"] - row["stop"])
    rank, amount = weeks[row["week"]].get(sym, [0, None])
    pair = prior.pf.rv.pair(dict(row, amount=amount), weeks)
    bits = [
        room,
        touch.any() and inside[-1],
        touch[:2].any() and inside[1:].all(),
        pair["sign"] == 1,
        1 <= rank <= 20,
        aligned(o.FIVE),
        aligned(12 * o.FIVE),
        aligned(48 * o.FIVE),
        row["swept"],
        row["recovery"],
    ]
    return {"bits": [bool(v) for v in bits], "rank": rank, "near": near, **pair}


def ranks():
    earlier, _ = prior.pf.rv.past()
    broad = prior.a.read(prior.a.RANKS)
    symbols = set(w.feed.config()["symbols"]) | set(f.config()["extra"])
    assert len(symbols) == 82
    now = {
        k: prior.a.restricted(values, symbols) for k, values in broad["weekly"].items()
    }
    old = prior.tr.weeks(
        {
            "freeze_utc": "2025-11-24",
            "symbols": sorted(set(symbols) - set(w.feed.config()["symbols"])),
        },
        broad,
        prior.tr.read(prior.tr.INPUTS)["november"],
    )
    bridge = "2025-11-17"
    now[bridge] = {**earlier[bridge], **old[bridge]}
    return earlier, now


def old_parts():
    books, batches, checks, versions = f.family.sources()
    history = prior.e.a.existing()
    out = {}
    for n, book in books.items():
        rows = f.signed_rows(batches, n)
        keep = {r["event"] for r in rows}
        tickets = [t for t in book["tickets"] if t["event"] in keep]
        out[n] = [(book, (rows, tickets), history[n][0][2], {}), history[n][0]]
    return out, checks, versions


def expanded(n):
    packet = f.read(f"okx82-{n}-scan.json.gz")["packet"]
    book = f.read(f"okx82-{n}-orders.json.gz")["book"]
    rates = f.read(f"okx82-{n}-inputs.json.gz")["q"]["funding"]
    return book, (f.standard(packet)[1], book["tickets"]), rates, {}


def frame(parts, old, extra, weeks):
    """Merge before allocating. No same-symbol event may be counted twice."""
    rows, tickets, cache, seen, meta, fees, alt = [], [], {}, set(), {}, {}, []
    window = parts[0][0]["window"]
    for book, (current, orders), payments, _ in parts:
        assert book["window"] == window
        ids = {t["event"] for t in orders if not t["draw"]}
        assert (
            len(ids) == len(current)
            and ids == {r["event"] for r in current}
            and not ids & seen
        )
        seen.update(ids)
        rows.extend(current)
        tickets.extend(orders)
        alt.extend(t for t in book["alternative"] if t["event"] in ids)
        for s in {t["symbol"] for t in orders}:
            info = book["instruments"][s]
            prev = meta.setdefault(s, info)
            assert (prev["start"], prev["ohlc_sha256"]) == (
                info["start"],
                info["ohlc_sha256"],
            ), s
            assert fees.setdefault(s, payments[s])["ticks"] == payments[s]["ticks"]
            if s in extra:
                assert f.digest(extra[s]) == info["ohlc_sha256"], s
    assert len({(v["event"], v["draw"]) for v in tickets}) == len(tickets)
    actual = {t["event"]: t for t in tickets if not t["draw"]}
    for t in tickets:
        k = rule.window(t)
        s, i, j = k
        if s in extra:
            arr = extra[s]
            l, u = arr[:, 0].searchsorted([i, j])
            cache[k] = ("wider", arr[l:u])
        else:
            cache[k] = old[k]
    px, grid = rule.market(
        {"instruments": meta, "window": window}, tickets, fees, cache
    )
    features = {}
    for v in rows:
        t = actual[v["event"]]
        assert [
            v[k] for k in ("entry_time", "entry", "symbol", "score", "side", "model")
        ] == [t[k] for k in ("time", "price", "symbol", "score", "side", "model")]
        features[v["event"]] = feature(v, cache[rule.window(t)][1], weeks)
    return ((rows, tickets), px, grid, features), {"book": {"alternative": alt}}


def assess(frames, policy, detail=False):
    """Use original native-ticket allocation and matched per-clock account marks."""
    rows = {v["event"]: v for fr in frames.values() for v in fr[0][0]}
    accounts, nav = {}, {}
    for n, ((events, tickets), mkt, grid, facts) in frames.items():
        keep = {v["event"] for v in events if qualifies(v, facts[v["event"]], policy)}
        part, curves = {}, {}
        for group, ts in rule.parent.chain.cc.groups(
            [t for t in tickets if t["event"] in keep]
        ):
            rec = c.allocate(ts, mkt, grid, sample_at=slice(None))
            curves[group] = (grid, rec.pop("sampled_equity"))
            part[group] = rec
            if group == "all":
                part["independent"] = [
                    {k: t[k] for k in ("event", "matches", "net_r")} for t in ts
                ]
        accounts[n], nav[n] = part, curves
    pieces = list(accounts.values())
    group = {"signals": sum(len(v["independent"]) for v in pieces)}
    for g in KEYS:
        group[g] = rule.aggregate(
            [p[g] for p in pieces], [x[g] for x in nav.values()], rows
        )
    stats = prior.pf.stats(pieces, group, rows)
    assert abs(sum(group["all"]["monthly"].values()) - stats["net"]) < 1e-6
    if not detail:
        return stats
    stats.update(
        peak=group["all"]["peak"],
        trough=group["all"]["trough"],
        monthly=group["all"]["monthly"],
        maximum_exposure=group["all"]["max_exposure"],
        matched_trades=group["matched"]["trades"],
        skips=dict(Counter(reason for p in pieces for _, reason in p["all"]["skips"])),
    )
    return stats, accounts, nav, group


def qualifies(v, meta, policy):
    choice = policy.get(v["model"][-1])
    if choice == "original":
        return v["recovery"] and "edge_liquid" in meta["rules"]
    return choice in meta["rules"]


def select(scores, high_win):
    choices = [k for k, z in scores.items() if z["trades"] and z["max_dd"] <= 0.35]
    if high_win:
        possible = [
            k for k in choices if scores[k]["win_rate"] > 0.65 and scores[k]["net"] > 0
        ]
        if possible:
            choices = possible
    return min(choices, key=lambda k: (-scores[k]["net"], -scores[k]["trades"], k))


def candidates(frames):
    """Selection never receives a later-period frame, or ranks from the larger universe."""
    assert tuple(frames) == f.NAMES[:3]
    selected = {"profit": {}, "win65": {}}
    table = {}
    for model in MODELS:
        choices = (*RULES, "original") if model == "D" else RULES
        scores = {tag: assess(frames, {model: tag}) for tag in choices}
        table[model] = scores
        for key, pick in selected.items():
            pick[model] = select(scores, key == "win65")
    return {"selected": selected, "trials": table}


def options(lock):
    results = {
        "reference": {"D": "original"},
        "unfiltered": dict.fromkeys(MODELS, "all"),
    }
    for key, choice in lock["selected"].items():
        results[key] = choice
        for added in ("A", "AB", "ABC"):
            results[key + "_reference_" + added] = {
                "D": "original",
                **{k: choice[k] for k in added},
            }
        for tag in MODELS:
            results[key + "_without_" + tag] = {
                k: v for k, v in choice.items() if k != tag
            }
            results[key + "_only_" + tag] = {tag: choice[tag]}
    return results


def csvout(name, records):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(records[0]))
    writer.writeheader()
    writer.writerows(records)
    path = ROOT / ("okx82-" + name + ".csv")
    raw = buf.getvalue().encode("utf-8-sig")
    if path.exists():
        assert path.read_bytes() == raw
    else:
        path.write_bytes(raw)


def stamps(t):
    return datetime.fromtimestamp(int(t) / 1000, timezone.utc).isoformat()


def ledger(frames, accounts, stats, group):
    records = []
    sums = {k: {m: [] for m in MODELS} for k in KEYS}
    growth = {k: 1.0 for k in KEYS}
    for n, ((events, tickets), _, _, features) in frames.items():
        index = {v["event"]: v for v in events}
        receipt = {(t["event"], t["draw"]): t for t in tickets}
        part = accounts[n]
        paid = {x["event"]: x for x in part["all"]["accepted"]}
        skipped = dict(part["all"]["skips"])
        assert not paid.keys() & skipped.keys()
        assert set(paid) | set(skipped) == {v["event"] for v in part["independent"]}
        for v in sorted(
            (index[k] for k in paid.keys() | skipped.keys()),
            key=lambda v: (v["entry_time"], -v["score"], v["event"]),
        ):
            k = v["event"]
            info = features[k]
            t = receipt[k, 0]
            item = {
                "纽约周": v["week"],
                "合约": v["symbol"],
                "模型": v["model"],
                "方向": "多" if v["side"] == 1 else "空",
                "恢复": int(v["recovery"]),
                "确认UTC": stamps(v["t"]),
                "确认价": v["close"],
                "近沿": info["near"],
                "中轴": v["mid"],
                "远沿": v["target"],
                "止损": v["stop"],
                "评分": v["score"],
                "前周排名": info["rank"],
                "放量": int(info["bits"][3]),
                "报价UTC": stamps(t["time"]),
                "报价": t["price"],
                "账户状态": skipped.get(k, "已成交"),
                "入场权益U": None,
                "持仓数量": None,
                "初始风险U": None,
                "中轴腿退出UTC": None,
                "远沿腿退出UTC": None,
                "毛盈亏U": None,
                "手续费U": None,
                "滑点U": None,
                "资金费成本U": None,
                "净盈亏U": None,
                "配对数": t["matches"],
                "随机1净R": receipt.get((k, 1), {}).get("net_r"),
                "随机2净R": receipt.get((k, 2), {}).get("net_r"),
                "事件ID": k,
            }
            if k in paid:
                admission = paid[k]
                for title, field in zip(
                    ("入场权益U", "持仓数量", "初始风险U"), ("equity", "units", "risk")
                ):
                    item[title] = admission[field] * growth["all"]
                legs = sorted(t["legs"], key=lambda leg: leg["key"])
                item["中轴腿退出UTC"], item["远沿腿退出UTC"] = [
                    stamps(leg["exit_time"]) for leg in legs
                ]
                for title, field in zip(
                    ("毛盈亏U", "手续费U", "滑点U", "资金费成本U", "净盈亏U"),
                    ("gross", "fees", "friction", "funding", "net"),
                ):
                    item[title] = (
                        item["初始风险U"] * sum(leg[field] for leg in legs) / 2
                    )
                assert abs(item["净盈亏U"] - admission["net"] * growth["all"]) < 1e-7
            records.append(item)
        for label in KEYS:
            for money in part[label]["accepted"]:
                sums[label][index[money["event"]]["model"][-1]].append(
                    growth[label] * money["net"]
                )
            growth[label] *= part[label]["end"] / c.CAPITAL
    attr = {}
    for name in MODELS:
        arr = sums["all"][name]
        if not arr:
            continue
        win = [v for v in arr if v > 0]
        loss = [-v for v in arr if v < 0]
        attr[name] = {
            "trades": len(arr),
            "wins": len(win),
            "win_rate": len(win) / len(arr),
            "payoff": np.mean(win) / np.mean(loss) if win and loss else None,
            "net": sum(arr),
            **{k: sum(sums[k][name]) for k in KEYS[1:]},
        }
    assert sum(q["trades"] for q in attr.values()) == stats["trades"]
    assert len(records) == stats["signals"]
    for key in KEYS:
        assert (
            abs(
                sum(q["net" if key == "all" else key] for q in attr.values())
                - group[key]["net"]
            )
            < 1e-6
        )
    return records, attr


def compare(frames, receipts, lock, suffix, benchmark=None):
    stats, details, paid = {}, {}, {}
    ids = {k: v for fr in frames.values() for k, v in fr[3].items()}
    assert len(ids) == sum(len(fr[3]) for fr in frames.values())
    events = {r["event"]: r for fr in frames.values() for r in fr[0][0]}
    tickets = {(t["event"], t["draw"]): t for fr in frames.values() for t in fr[0][1]}
    assert len(tickets) == sum(len(fr[0][1]) for fr in frames.values())
    assert ids.keys() == events.keys()
    plans = options(lock)
    record = {"accounts": {n: {} for n in frames}, "gates": {k: [] for k in ids}}
    for tag, policy in plans.items():
        val, accounts, nav, group = assess(frames, policy, True)
        stats[tag] = val
        for n, part in accounts.items():
            record["accounts"][n][tag] = part
            for row in part["independent"]:
                record["gates"][row["event"]].append(tag)
            if benchmark and tag == "reference":
                assert part == benchmark[n]["rank82"], (n, "D reference drift")
        if tag in ("reference", "unfiltered", "profit", "win65"):
            info = rule.interval(
                list(accounts.values()),
                events,
                tickets,
                json.loads((rule.ROOT / "config.json").read_text()),
            )
            rows, attr = ledger(frames, accounts, val, group)
            details[tag] = {"models": attr, "interval": info}
            if suffix == "expanded" or tag in ("profit", "win65"):
                csvout(suffix + "-" + tag, rows)
            paid[tag] = group
            if suffix == "expanded" and tag in ("profit", "win65"):
                times, levels = [], []
                for n in frames:
                    grid, curve = nav[n]["all"]
                    start = 289 if times else 288
                    scaled = (levels[-1] if levels else c.CAPITAL) / c.CAPITAL
                    levels.extend((curve[start:] * scaled).tolist())
                    times.extend(grid[start:].tolist())
                assert abs(levels[-1] - val["end"]) < 1e-6
                assert abs(c.drawdown(np.array(levels))[0] - val["max_dd"]) < 1e-9
                h.save(
                    ROOT / f"okx82-{tag}-equity.json.gz",
                    {"utc_ms": times, "equity": levels},
                )
    audit = w.x.details(paid, frames, receipts, record)
    h.save(
        ROOT / f"okx82-{suffix}-records.json.gz",
        {"details": details, "accounts": record, "features": ids},
    )
    return {"stats": stats, "details": details, "stress": audit}


def inspect_frames(parts, old, extra, weeks):
    frames, receipts = {}, {}
    for name, z in parts.items():
        frames[name], receipts[name] = frame(z, old, extra.get(name, {}), weeks)
    facts = {k: a for fr in frames.values() for k, a in fr[3].items()}
    version = mask(facts)
    return frames, receipts, version


def engines():
    import nautilus_trader
    import pandas as pd

    return [
        platform.python_version(),
        np.__version__,
        pd.__version__,
        nautilus_trader.__version__,
    ]


def develop(old):
    cfg = f.config()
    assert list(RULES) == cfg["rules"]
    parts, checks, ver = old_parts()
    assert engines() == ver
    earlier, _ = prior.pf.rv.past()
    dev = {k: parts[k] for k in f.NAMES[:3]}
    frames, receipts, version = inspect_frames(dev, old, {}, earlier)
    lock = candidates(frames)
    lock.update(
        versions=ver,
        vectorbt=version,
        config=o.sha(ROOT / "config.json"),
        sources=checks,
    )
    h.save(ROOT / "okx82-selection.json.gz", lock)
    csvout(
        "selection",
        [
            dict(model=model, rule=key, **row)
            for model, items in lock["trials"].items()
            for key, row in items.items()
        ],
    )
    report = {"development": compare(frames, receipts, lock, "development")}
    later = {k: parts[k] for k in f.HALVES}
    frames, receipts, version2 = inspect_frames(later, old, {}, earlier)
    assert version == version2
    report["original26"] = compare(frames, receipts, lock, "original26")
    h.save(ROOT / "okx82-early.json.gz", report)
    print("locked", lock["selected"], flush=True)


def complete(old, extra):
    cfg = f.config()
    lock = f.read("okx82-selection.json.gz")
    assert engines() == lock["versions"] and lock["config"] == o.sha(
        ROOT / "config.json"
    )
    parts, checks, ver = old_parts()
    assert checks == lock["sources"]
    _, weeks = ranks()
    wide = prior.groups()
    rows = {n: [*parts[n], expanded(n), *wide[n][1:]] for n in f.HALVES}
    frames, receipts, version = inspect_frames(rows, old, extra, weeks)
    assert version == lock["vectorbt"]
    benchmark = w.feed.archived(prior.ROOT, "okx82-accounts.json.gz")["record"][
        "accounts"
    ]
    report = f.read("okx82-early.json.gz")
    report["expanded"] = compare(frames, receipts, lock, "expanded", benchmark)
    csvout(
        "comparisons",
        [
            dict(
                scope=scope,
                policy=tag,
                **{k: v for k, v in amounts.items() if k not in ("monthly", "skips")},
            )
            for scope, comp in report.items()
            for tag, amounts in comp["stats"].items()
        ],
    )
    h.save(ROOT / "okx82-marks.json.gz", w.checks(old))
    out = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "versions": ver,
        "vectorbt": version,
        "policies": options(lock),
        "parents": cfg["parents"],
        "periods": report,
        "files": {
            q.name: o.sha(q)
            for q in [ROOT / "config.json", *sorted(ROOT.glob("okx82-*"))]
        },
        "sources": {
            q.name: o.sha(q)
            for q in map(
                Path,
                (
                    __file__,
                    f.__file__,
                    c.__file__,
                    rule.__file__,
                    w.x.__file__,
                    prior.__file__,
                ),
            )
        },
        "training_eligible": False,
        "production_eligible": False,
    }
    path = ROOT / "summary.json"
    out = json.loads(gzip.decompress(c.pack(out)))
    if path.exists():
        saved = json.loads(path.read_text())
        assert all(
            saved[k] == val
            for k, val in out.items()
            if k not in ("created_utc", "code")
        )
    else:
        path.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def send(old, extra=None):
    """Transport only in memory and avoid loss of native price precision."""
    data = {"old:" + str(i): x for i, (_, x) in enumerate(old.values())}
    data.update(
        {f"{n}:{s}": x for n, items in (extra or {}).items() for s, x in items.items()}
    )
    data["keys"] = np.array(
        json.dumps([[s, int(i), int(j), src] for (s, i, j), (src, x) in old.items()])
    )
    buf = io.BytesIO()
    np.savez(buf, **data)
    subprocess.run(
        [str(Path.home() / ".local/bin/nautilus-python"), "-m", MODULE, "evaluate"],
        input=buf.getvalue(),
        check=True,
    )


def receive():
    old, extra = {}, {}
    with np.load(io.BytesIO(sys.stdin.buffer.read()), allow_pickle=False) as raw:
        for idx, (s, i, j, src) in enumerate(json.loads(str(raw["keys"]))):
            old[s, i, j] = (src, raw[f"old:{idx}"])
        for k in raw.files:
            if k == "keys" or k.startswith("old:"):
                continue
            n, s = k.split(":")
            extra.setdefault(n, {})[s] = raw[k]
    if extra:
        complete(old, extra)
    else:
        develop(old)


if __name__ == "__main__":
    if sys.argv[1:] == ["evaluate"]:
        receive()
    else:
        marks = f.restore_marks()
        send(marks)
        send(marks, f.restore())

"""Audit fixed-path M1 hit-rate ceilings and compare executable split policies.

All fills and extension choices are fixed by the parent. The ceiling inspects
outcomes only in the diagnostics after admission. Entry-time sizing can see
only the frozen quote, stop, first limit, policy and cost grid.
"""

from __future__ import annotations

import gzip
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import m1_four_exits as x

c, u, b, j, f, o = x.c, x.u, x.b, x.j, x.f, x.o
ROOT = x.ROOT.parent / "exp-spike-m1-four-capture-okx82-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1_four_capture"
write_csv = j.r.scoped(b.csvout, ROOT=ROOT)
send = j.r.scoped(b.send, MODULE=MODULE)


def cover(t, mode, grid):
    """Select a share before any fill from signed quote PnL, fees and assumed market slippage."""
    entry, mid, side = t["price"], t["targets"][0], t["side"]
    stop = t["stop"]
    if mode == "entry":
        stop = entry
    if mode == "fee":
        unit = 1e-10 if t["symbol"] in ("PEPE-USDT-SWAP", "SHIB-USDT-SWAP") else 1e-7
        raw = entry * (1 + side * c.TAKER) / (1 - side * c.TAKER)
        cost = side * math.ceil(side * raw / unit - 1e-8) * unit
        if side * (mid - cost) >= unit - 1e-7 * unit:
            stop = cost
    entry_cost = entry * (c.TAKER + c.SLIP)
    gain = side * (mid - entry) - entry_cost - mid * c.MAKER
    residual = side * (stop - entry) - entry_cost - stop * (c.TAKER + c.SLIP)
    return next((w for w in grid if w * gain + (1 - w) * residual > 0), grid[-1])


def ceiling(legs):
    return sum(max(l["net"] for l in pair) > 0 for pair in legs)


def pick(table):
    viable = [k for k, v in table.items() if v["max_dd"] <= 0.35 and v["families"] == 4]
    positive = [k for k in viable if table[k]["net"] > 0]

    def net(k):
        v = table[k]
        return v["net"], v["trades"], v["payoff"] or 0

    for name, keys in [
        ("above65", [k for k in positive if table[k]["win_rate"] > 0.65]),
        ("at60", [k for k in positive if table[k]["win_rate"] >= 0.6]),
    ]:
        if keys:
            return {
                "net": max(viable, key=net),
                "hit": max(keys, key=net),
                "gate": name,
            }
    return {
        "net": max(viable, key=net),
        "hit": max(positive or viable, key=lambda k: (table[k]["win_rate"], net(k))),
        "gate": "highest" if positive else "no_positive",
    }


def templates(lock):
    plans = lock["plans"]

    def amend(mode):
        return {m: [v[0], mode, v[2]] for m, v in plans["common"].items()}

    return {
        "baseline": plans["baseline"],
        "family": plans["family"],
        "common": plans["common"],
        "fee": amend("fee"),
        "entry": amend("entry"),
    }


def compute(dataset, entry, plan, share, grid):
    frames = {}
    for n, (frame, index) in dataset.items():
        (events, tickets), marks, times, meta = frame
        keep = {v["event"] for v in events if b.qualifies(v, meta[v["event"]], entry)}
        selected = []
        for t in tickets:
            if t["event"] not in keep:
                continue
            _, mode, ext = plan[t["model"][-1]]
            w = cover(t, mode, grid) if share == "cover" else float(share)
            selected.append(x.weighted(t, (w, mode, ext), index, grid))
        frames[n] = ((events, selected), marks, times, meta)
    return frames


def audit(frames, entry):
    stats, accounts, nav, group = x.assess(frames, entry, True)
    wanted = {
        t["event"]: t for frame in frames.values() for t in frame[0][1] if not t["draw"]
    }
    ids = [v["event"] for a in accounts.values() for v in a["all"]["accepted"]]
    limit = ceiling([wanted[k]["legs"] for k in ids])
    assert stats["wins"] <= limit <= stats["trades"] == len(ids)
    cash = sorted(v for _, v in b.prior.pf.amounts(list(accounts.values())))
    out = dict(
        x.small(stats),
        families=len({wanted[i]["model"] for i in ids}),
        upper_wins=limit,
        upper_rate=limit / len(ids),
        largest=cash[-1],
        best5=sum(cash[-5:]),
        best10=sum(cash[-10:]),
    )
    return out, ids, accounts, nav, group


def save_detail(label, frames, plan, info):
    v, _, acc, nav, group = info
    rows, attr = b.ledger(x.export_view(frames), acc, v, group)
    tickets = {t["event"]: t for a in frames.values() for t in a[0][1] if not t["draw"]}
    equity = []
    for n in frames:
        _times, curve = nav[n]["all"]
        factor = equity[-1] / 1000 if equity else 1
        equity.extend((curve[289 if equity else 288 :] * factor).tolist())
    assert len(equity) == 365 * 288 + 1 and abs(equity[-1] - v["end"]) < 1e-6
    assert abs(c.drawdown(x.np.asarray(equity))[0] - v["max_dd"]) < 1e-9
    for row in rows:
        t = tickets[row["事件ID"]]
        _, p, e = plan[t["model"][-1]]
        row.update({"中轴比例": t["legs"][0]["weight"], "保护": p, "延伸倍数": e})
    write_csv(label, rows)
    return attr


def run(old, extra):
    q = json.loads((ROOT / "config.json").read_text())
    assert q["parent_hash"] == o.sha(x.ROOT / "summary.json")
    history = json.loads((x.ROOT / "summary.json").read_text())
    assert all(o.sha(x.ROOT / k) == v for k, v in history["files"].items())
    original, _ = u.config()
    assert all(
        q[k] == original[k] for k in ("risk", "costs", "controls", "entries", "dates")
    )
    assert b.engines() == history["versions"]
    data, _, facts = u.source(q["entries"])
    _, weeks = b.ranks()

    def load(n):
        frame, alt, jobs = u.prepare(data[n], old, extra[n], facts, weeks)
        assert (x.ROOT / f"okx82-{n}-legs.json.gz").exists()
        paid = u.replay(n, jobs, original)
        index = x.indexed(frame, alt, paid, dict(original, fractions=q["shares"]))
        assert index[0] == history["vectorbt"]
        return frame, index

    dataset = {j.FIRST: load(j.FIRST)}
    options = [str(w) for w in q["shares"]] + ["cover"]
    selected = {}
    models = {}
    rows = []
    for period in ("first", "later", "annual"):
        if period == "later":
            dataset[j.LAST] = load(j.LAST)
        sample = (
            dataset
            if period == "annual"
            else {k: dataset[k] for k in [j.FIRST if period == "first" else j.LAST]}
        )
        for tag, entry in q["entries"].items():
            selected.setdefault(tag, {})
            for name, plan in templates(history["lock"][tag]).items():
                ids = None
                values = {}
                for share in options:
                    frame = compute(sample, entry, plan, share, q["shares"])
                    info = audit(frame, entry)
                    v, accepted = info[:2]
                    if ids is None:
                        ids = accepted
                    assert accepted == ids
                    values[share] = v
                    if (
                        name in ("baseline", "common", "family")
                        and share == str(plan["A"][0])
                        and len({p[0] for p in plan.values()}) == 1
                    ):
                        earlier = history["periods"][period][tag][name]["stats"]
                        assert abs(v["net"] - earlier["net"]) < 1e-6
                    if period == "annual" and share == selected[tag][name]["hit"]:
                        models[tag + "-" + name] = save_detail(
                            tag + "-" + name + "-hit", frame, plan, info
                        )
                if period == "first":
                    selected[tag][name] = pick(values)
                lock = selected[tag][name]
                rows.extend(
                    dict(
                        period=period,
                        path=tag,
                        policy=name,
                        share=s,
                        net_choice=s == lock["net"],
                        hit_choice=s == lock["hit"],
                        gate=lock["gate"],
                        **v,
                    )
                    for s, v in values.items()
                )
            print(period, tag, flush=True)
        if period == "first":
            f.h.save(ROOT / "okx82-lock.json.gz", selected)
    write_csv("weights", rows)
    write_csv("choices", [v for v in rows if v["net_choice"] or v["hit_choice"]])
    out = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "parent": q["parent_hash"],
        "versions": b.engines(),
        "vectorbt": history["vectorbt"],
        "selected": selected,
        "models": models,
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path, (__file__, u.__file__, x.__file__, x.alloc.__file__, b.__file__)
            )
        },
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx82-*"))]
        },
        "training_eligible": False,
        "production_eligible": False,
    }
    path = ROOT / "summary.json"
    out = json.loads(gzip.decompress(c.pack(out)))
    if path.exists():
        saved = json.loads(path.read_text())
        assert all(
            saved[k] == v for k, v in out.items() if k not in ("code", "created_utc")
        )
    else:
        path.write_text(json.dumps(out, allow_nan=False, indent=2) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["evaluate"]:
        j.r.scoped(b.receive, complete=run)()
    else:
        send(*u.warm())

"""Staged exit selection on immutable M1 admissions and independently funded controls.

Run in the project venv. VectorBT broadcasts the split on paired Nautilus
legs. A family choice is ranked only after sizing and marking the actual
shared book. No cash is re-injected at the flat half-year boundary.
"""

from __future__ import annotations

import gzip
import io
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from itertools import product
from pathlib import Path

import numpy as np

from . import m1_exit_allocation as alloc
from . import m1_exit_native as u

b, f, j, c, o, ROOT = u.b, u.f, u.j, u.c, u.o, u.ROOT
MODULE = "yoyo.research_workspace.spike_goal.m1_four_exits"
send = j.r.scoped(b.send, MODULE=MODULE)
write_csv = j.r.scoped(b.csvout, ROOT=ROOT)
assess = j.r.scoped(b.assess, c=alloc)
BASE = (0.5, "fee", 0)
STAGES = ("fractions", "protect", "extensions", "fractions")
MODELS = b.MODELS


def split_grid(x, fractions):
    """Each row is one frozen event, match, protection policy and extension. Columns are native legs."""
    script = """
import sys,io,numpy as np,vectorbt as vbt
data=np.load(io.BytesIO(sys.stdin.buffer.read()))
x=data["net"]
factory=vbt.IndicatorFactory(input_names=["mid","far"],param_names=["share"],output_names=["net"])
out=factory.from_apply_func(lambda mid,far,share: share*mid+(1-share)*far).run(x[:,0],x[:,1],list(data["shares"]))
np.savez(sys.stdout.buffer,net=out.net.to_numpy(),version=vbt.__version__)
"""
    raw = io.BytesIO()
    np.savez(raw, net=x, shares=fractions)
    data = subprocess.check_output(
        [str(Path.home() / ".local/bin/vectorbt-python"), "-c", script],
        input=raw.getvalue(),
    )
    with np.load(io.BytesIO(data), allow_pickle=False) as v:
        net = v["net"]
        assert np.allclose(
            net,
            x[:, 0, None] * np.array(fractions)
            + x[:, 1, None] * (1 - np.array(fractions)),
            rtol=0,
            atol=1e-12,
        )
        return str(v["version"]), net


def indexed(frame, alt, receipts, q):
    tickets = frame[0][1]
    original = {u.cap.key(t): t for t in tickets}
    main = {
        ("fee", 0, *k): sorted(t["legs"], key=lambda l: l["key"])
        for k, t in original.items()
    }
    reverse = {
        ("fee", 0, *k): sorted(t["legs"], key=lambda l: l["key"])
        for k, t in alt.items()
    }
    for name, out in (("main", main), ("other", reverse)):
        for p, e, k, d, legs in receipts[name]:
            assert (p, e, k, d) not in out
            out[p, e, k, d] = legs
    assert set(main) == {
        (p, e, *k) for p, e, k in product(q["protect"], q["extensions"], original)
    }
    assert reverse.keys() <= main.keys()
    all_pairs = [*main.values(), *reverse.values()]
    for (p, e, k, d), legs in main.items():
        t = original[k, d]
        assert all(t["i"] <= v["j"] <= t["end_i"] for v in legs)
        assert [v["key"][-2:] for v in legs] == ["/0", "/1"]
        mid = next(v for v in t["legs"] if v["key"].endswith("/0"))
        # No trial can alter the first target or protection before its actual fill.
        assert (mid["j"], mid["reason"]) == (legs[0]["j"], legs[0]["reason"])
        assert abs(mid["net"] - legs[0]["net"]) < 1e-6
    version, net = split_grid(
        np.array([[l["net"] for l in pair] for pair in all_pairs]), q["fractions"]
    )
    lookup = {id(pair): row for pair, row in zip(all_pairs, net)}
    return (
        version,
        {k: (legs, lookup[id(legs)]) for k, legs in main.items()},
        {k: (legs, lookup[id(legs)]) for k, legs in reverse.items()},
    )


def weighted(t, spec, index, shares, stress=False):
    w, p, e = spec
    key = (p, e, t["event"], t["draw"])
    _, main, reverse = index
    l, net = main[key]
    i = shares.index(w)
    if stress and key in reverse and reverse[key][1][i] < net[i]:
        l, net = reverse[key]
    legs = [dict(v, weight=part) for v, part in zip(l, (w, 1 - w))]
    return dict(t, legs=legs, last=max(v["j"] for v in legs), net_r=float(net[i]))


def materialize(dataset, policy, plan, shares, stress=False):
    frames = {}
    for n, (frame, index) in dataset.items():
        (rows, tickets), market, grid, facts = frame
        keep = {v["event"] for v in rows if b.qualifies(v, facts[v["event"]], policy)}
        chosen = [
            weighted(t, plan[t["model"][-1]], index, shares, stress)
            for t in tickets
            if t["event"] in keep
        ]
        frames[n] = ((rows, chosen), market, grid, facts)
    return frames


def rank(options, win_first):
    eligible = [k for k, v in options.items() if v["eligible"]]
    if win_first:
        good = [
            k
            for k in eligible
            if options[k]["win_rate"] > 0.65 and options[k]["net"] > 0
        ]
        eligible = good or eligible
    return max(
        eligible,
        key=lambda k: (
            options[k]["net"],
            options[k]["trades"],
            options[k]["payoff"] or 0,
        ),
    )


def routes(q, score):
    """Change exactly one coordinate of the frozen incumbent. Score sees the first half only."""
    records, selected = [], {}
    baseline = {m: BASE for m in MODELS}
    min_fills = 0.8 * score(baseline)["trades"]
    for mode in ("family", "common", "win65"):
        plan = baseline.copy()
        for step, (axis, field) in enumerate(zip((0, 1, 2, 0), STAGES), 1):
            for group in [MODELS] if mode == "common" else list(MODELS):
                candidates, stats = {}, {}
                prior = plan[group[0]][axis]
                for value in dict.fromkeys([prior, *q[field]]):
                    test = plan.copy()
                    for m in group:
                        change = list(plan[m])
                        change[axis] = value
                        test[m] = tuple(change)
                    z = score(test)
                    valid = (
                        z["trades"] >= min_fills
                        and z["max_dd"] <= 0.35
                        and set(z["counts"]) == set(MODELS)
                    )
                    candidates[value] = test
                    stats[value] = dict(z, eligible=valid)
                pick = rank(stats, mode == "win65")
                for value, z in stats.items():
                    records.append(
                        dict(
                            mode=mode,
                            step=step,
                            field=field,
                            group=group,
                            prior=prior,
                            value=value,
                            chosen=value == pick,
                            **z,
                        )
                    )
                plan = candidates[pick]
        selected[mode] = plan
    return dict(baseline=baseline, **selected), records


def small(stats):
    return {k: v for k, v in stats.items() if k not in ("monthly", "skips")}


def train(first, q):
    assert list(first) == [j.FIRST]
    lock = {}
    table = []
    for tag, entry in q["entries"].items():
        cache = {}

        def score(plan, entry=entry, cache=cache):
            key = tuple(plan[m] for m in MODELS)
            if key not in cache:
                frames = materialize(first, entry, plan, q["fractions"])
                record, accounts, _, _ = assess(frames, entry, True)
                hits = accounts[j.FIRST]["all"]["accepted"]
                counts = Counter(v["model"][-1] for v in hits)
                cache[key] = dict(small(record), counts=dict(counts))
            return cache[key]

        plans, records = routes(q, score)
        lock[tag] = {"plans": plans, "distinct": len(cache), "steps": len(records)}
        table.extend(dict(path=tag, **v) for v in records)
    return lock, table


def export_view(frames):
    """The historical CSV writer averages its two inputs. Pass twice each contribution for that view only."""
    out = {}
    for n, ((events, tickets), mkt, grid, facts) in frames.items():
        projected = []
        for t in tickets:
            legs = []
            for leg in t["legs"]:
                amounts = {
                    k: leg[k] * 2 * leg["weight"]
                    for k in ("fees", "gross", "friction", "funding", "net")
                }
                legs.append({**leg, **amounts})
            projected.append(dict(t, legs=legs))
        out[n] = ((events, projected), mkt, grid, facts)
    return out


def summarize(dataset, entry, plan, q, filetag=None):
    frames = materialize(dataset, entry, plan, q["fractions"])
    stats, accounts, nav, group = assess(frames, entry, True)
    rows, models = b.ledger(export_view(frames), accounts, stats, group)
    tickets = {u.cap.key(t): t for x in frames.values() for t in x[0][1]}
    events = {v["event"]: v for x in frames.values() for v in x[0][0]}
    boot = b.rule.interval(list(accounts.values()), events, tickets, q)
    downside = materialize(dataset, entry, plan, q["fractions"], True)
    stress = assess(downside, entry, True)[0]
    reasons = Counter()
    for v in rows:
        k = v["事件ID"]
        t = tickets[k, 0]
        mid, far = t["legs"]
        w, p, e = plan[t["model"][-1]]
        digits = 10 if t["symbol"] in ("SHIB-USDT-SWAP", "PEPE-USDT-SWAP") else 7
        v.update(
            {
                "中轴比例": w,
                "首盈后保护": p,
                "延伸倍数": e,
                "第二目标": u.targets(t, e, digits)[1],
                "中轴腿成交价": None,
                "远沿腿成交价": None,
                "中轴腿原因": None,
                "远沿腿原因": None,
            }
        )
        if v["账户状态"] != "已成交":
            continue
        v.update(
            {
                "中轴腿成交价": mid["exit_price"],
                "远沿腿成交价": far["exit_price"],
                "中轴腿原因": mid["reason"],
                "远沿腿原因": far["reason"],
            }
        )
        reasons[f"{mid['reason']}/{far['reason']}"] += 1
        assert abs(v["净盈亏U"] - v["初始风险U"] * t["net_r"]) < 1e-7
    assert abs(sum(v["净盈亏U"] or 0 for v in rows) - stats["net"]) < 1e-6
    if filetag:
        write_csv(filetag, rows)
        if filetag.endswith(("family", "baseline")):
            equity = []
            for n in frames:
                grid, curve = nav[n]["all"]
                scale = equity[-1][1] / 1000 if equity else 1.0
                start = 289 if equity else 288
                equity.extend(
                    [int(t), float(v * scale)]
                    for t, v in zip(grid[start:], curve[start:])
                )
            assert abs(equity[-1][1] - stats["end"]) < 1e-6
            # Keep the timestamps implicit on the gap-free 5m grid.
            assert np.all(np.diff([t for t, _ in equity]) == o.FIVE)
            f.h.save(
                ROOT / f"okx82-{filetag}-equity.json.gz",
                {
                    "start": equity[0][0],
                    "step": o.FIVE,
                    "equity": [v for _, v in equity],
                },
            )
    return {
        "stats": stats,
        "models": models,
        "interval": boot,
        "exit_counts": dict(reasons),
        "stress": small(stress),
        "weekly": group["all"]["weekly_net"],
    }


def sensitivity(dataset, entry, plan, q):
    """Remove one selected exit term at a time, keeping the funded slot policy unchanged."""
    out = {}
    for i, k in enumerate(STAGES[:3]):
        alt = {
            m: tuple(BASE[a] if a == i else v for a, v in enumerate(spec))
            for m, spec in plan.items()
        }
        frames = materialize(dataset, entry, alt, q["fractions"])
        out[k] = small(assess(frames, entry, True)[0])
    return out


def draw_difference(base, result, q):
    """NY-week blocks of realized funded PnL, conditioned on actual admission and sizing."""
    weeks = sorted(set(base["weekly"]) | set(result["weekly"]))
    delta = np.array(
        [result["weekly"].get(w, 0) - base["weekly"].get(w, 0) for w in weeks]
    )
    assert np.isclose(sum(delta), result["stats"]["net"] - base["stats"]["net"])
    rng = np.random.default_rng(q["seed"])
    draws = rng.choice(delta, (q["bootstrap_draws"], len(weeks))).sum(axis=1)
    return {
        "weeks": len(weeks),
        "total": sum(delta),
        "ci95": np.quantile(draws, [0.025, 0.975]).tolist(),
    }


def run(old, extra):
    q, previous = u.config()
    assert b.engines() == previous["versions"]
    data, _, facts = u.source(q["entries"])
    _, weeks = b.ranks()

    def load(n):
        frame, alt, jobs = u.prepare(data[n], old, extra[n], facts, weeks)
        paid = u.replay(n, jobs, q)
        index = indexed(frame, alt, paid, q)
        assert index[0] == previous["vectorbt"]
        return frame, index

    first = {j.FIRST: load(j.FIRST)}
    lock, table = train(first, q)
    write_csv("selection", table)
    f.h.save(ROOT / "okx82-lock.json.gz", lock)
    print("frozen", lock, flush=True)
    later = {j.LAST: load(j.LAST)}
    results = {}
    summary = []
    for label, dataset in (
        ("first", first),
        ("later", later),
        ("annual", {**first, **later}),
    ):
        period = {}
        for tag, entry in q["entries"].items():
            trial = {}
            for name, plan in lock[tag]["plans"].items():
                filetag = f"{tag}-{name}" if label == "annual" else None
                item = summarize(dataset, entry, plan, q, filetag)
                stat = item["stats"]
                if name == "baseline" and (
                    tag == "locked" or (tag == "retrospective" and label == "annual")
                ):
                    key = label if tag == "locked" else "insample"
                    expected = previous["periods"][key]["profit"]["stats"]
                    for field, val in small(expected).items():
                        assert stat[field] == val or np.isclose(
                            stat[field], val, rtol=0, atol=1e-8
                        ), (field, stat[field], val)
                if name == "family":
                    item["without"] = sensitivity(dataset, entry, plan, q)
                if name != "baseline":
                    item["increment"] = draw_difference(trial["baseline"], item, q)
                trial[name] = item
                summary.append(
                    dict(
                        period=label,
                        path=tag,
                        mode=name,
                        **small(stat),
                        stress_net=item["stress"]["net"],
                    )
                )
            period[tag] = trial
        results[label] = period
    write_csv("results", summary)
    record = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "versions": b.engines(),
        "vectorbt": previous["vectorbt"],
        "parent": q["parent_hash"],
        "orders": {n: len(data[n][1]) for n in f.HALVES},
        "lock": lock,
        "periods": results,
        "sources": {
            p.name: o.sha(p)
            for p in map(
                Path,
                (
                    __file__,
                    u.__file__,
                    alloc.__file__,
                    j.__file__,
                    b.__file__,
                    f.__file__,
                    c.__file__,
                    u.cap.__file__,
                ),
            )
        },
        "files": {
            p.name: o.sha(p)
            for p in [ROOT / "config.json", *sorted(ROOT.glob("okx82-*"))]
        },
        "training_eligible": False,
        "production_eligible": False,
    }
    record = json.loads(gzip.decompress(c.pack(record)))
    path = ROOT / "summary.json"
    if path.exists():
        archived = json.loads(path.read_text())
        assert all(
            archived[k] == v
            for k, v in record.items()
            if k not in {"code", "created_utc"}
        )
    else:
        path.write_text(json.dumps(record, allow_nan=False, indent=2) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["evaluate"]:
        j.r.scoped(b.receive, complete=run)()
    else:
        send(*u.warm())

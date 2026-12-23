"""Choose each M1 membership change on one shared account, holding every other rule fixed.

Only admission changes. The comparison reuses the registered VectorBT masks,
NautilusTrader receipts, paired clocks and existing five-minute mark policy.
"""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import m1_four_book as b

f, r, c, o, h = b.f, b.f.r, b.c, b.o, b.h
ROOT = f.ROOT.parent / "exp-spike-m1-four-joint-okx82-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1_four_joint"
FIRST, LAST = f.HALVES
REFERENCE = {"D": "original"}
write_csv = r.scoped(b.csvout, ROOT=ROOT)
send = r.scoped(b.send, MODULE=MODULE)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    parent = f.config()
    assert (
        cfg["parent_config"] == o.sha(f.ROOT / "config.json")
        and cfg["parent"] == f.ROOT.name
    )
    assert cfg["order"] == b.MODELS and cfg["rules"] == list(b.RULES)
    assert all(cfg[k] == parent[k] for k in ("risk", "costs", "fixed", "controls"))
    return cfg


def eligible(pick, stats, counts):
    return stats["max_dd"] <= 0.35 and all(counts.get(m, 0) > 0 for m in pick)


def stepwise(frames, scoring=b.assess):
    """Compare identical opportunity books, retaining one rule per family and all failures."""
    assert tuple(frames) in [(FIRST,), f.HALVES]
    trials, locked = {}, {}
    cache = {}
    for mode in ("profit", "win65"):
        chosen = REFERENCE.copy()
        route = []
        for model in b.MODELS:
            contenders = (*b.RULES, "original") if model == "D" else b.RULES
            data, valid = {}, {}
            for name in contenders:
                pick = {**chosen, model: name}
                key = tuple(sorted(pick.items()))
                if key not in cache:
                    val, acc, _, _ = scoring(frames, pick, True)
                    counts = b.Counter(
                        t["model"][-1]
                        for z in acc.values()
                        for t in z["all"]["accepted"]
                    )
                    cache[key] = dict(
                        {k: v for k, v in val.items() if k not in ("monthly", "skips")},
                        by_model=dict(counts),
                        eligible=eligible(pick, val, counts),
                    )
                data[name] = cache[key]
                if data[name]["eligible"]:
                    valid[name] = data[name]
            if not valid:
                raise ValueError(("No admissible funded addition", mode, model))
            choice = b.select(valid, mode == "win65")
            chosen[model] = choice
            route.append({"model": model, "choice": choice, "scores": data})
        locked[mode] = chosen
        trials[mode] = route
    return {"selected": locked, "steps": trials, "distinct": len(cache)}


def persist(tag, lock):
    h.save(ROOT / f"okx82-{tag}.json.gz", lock)
    write_csv(
        tag,
        [
            dict(
                mode=mode,
                step=step["model"],
                rule=k,
                chosen=int(k == step["choice"]),
                **row,
            )
            for mode, steps in lock["steps"].items()
            for step in steps
            for k, row in step["scores"].items()
        ],
    )


def compare(frames, receipts, selected, tag):
    """Full-account, controls and attribution with position conflicts reevaluated each time."""
    facts = {k: a for fr in frames.values() for k, a in fr[3].items()}
    events = {v["event"]: v for fr in frames.values() for v in fr[0][0]}
    tickets = {(t["event"], t["draw"]): t for fr in frames.values() for t in fr[0][1]}
    source = json.loads((b.rule.ROOT / "config.json").read_text())
    paired = {"accounts": {n: {} for n in frames}, "gates": {k: [] for k in facts}}
    groups = {}
    out = {}
    for name, choice in {"reference": REFERENCE, **selected}.items():
        stats, accounts, nav, group = b.assess(frames, choice, True)
        rows, attr = b.ledger(frames, accounts, stats, group)
        intervals = b.rule.interval(list(accounts.values()), events, tickets, source)
        out[name] = {"stats": stats, "models": attr, "interval": intervals}
        groups[name] = group
        for n, acc in accounts.items():
            paired["accounts"][n][name] = acc
            for row in acc["independent"]:
                paired["gates"][row["event"]].append(name)
        if name != "reference":
            write_csv(tag + "-" + name, rows)
            for model in b.MODELS:
                smaller = {m: s for m, s in choice.items() if m != model}
                out[name].setdefault("without", {})[model] = b.assess(frames, smaller)
        if tag == "annual" and name == "profit":
            equity = []
            for n in frames:
                grid, curve = nav[n]["all"]
                scale = equity[-1][1] / 1000 if equity else 1.0
                start = 289 if equity else 288
                equity.extend(
                    [int(t), q * scale] for t, q in zip(grid[start:], curve[start:])
                )
            assert abs(equity[-1][1] - stats["end"]) < 1e-6
            h.save(ROOT / "okx82-annual-profit-equity.json.gz", equity)
    audit = widened_audit(groups, frames, receipts, paired)
    for k in groups:
        out[k]["exit_audit"] = audit[k]
    h.save(ROOT / f"okx82-{tag}-records.json.gz", paired)
    return out


widened_audit = b.w.x.details


def execute(old, extra):
    cfg = config()
    assert tuple(extra) == f.HALVES
    parts, _, versions = b.old_parts()
    assert b.engines() == versions
    _, weeks = b.ranks()
    other = b.prior.groups()
    source = f.read("okx82-expanded-records.json.gz")
    parent = json.loads((f.ROOT / "summary.json").read_text())
    assert all(o.sha(f.ROOT / k) == v for k, v in parent["files"].items())
    frames, receipts, summary = {}, {}, {}
    for n in f.HALVES:
        rows = [*parts[n], b.expanded(n), *other[n][1:]]
        frame, receipt = b.frame(rows, old, extra[n], weeks)
        for k, data in frame[3].items():
            pinned = source["features"][k]
            assert data == {
                key: amount for key, amount in pinned.items() if key != "rules"
            }
            data.update(rules=pinned["rules"])
        frames[n], receipts[n] = frame, receipt
        if n == FIRST:
            lock = stepwise(frames)
            persist("selection", lock)
            summary["first"] = compare(frames, receipts, lock["selected"], "first")
        else:
            summary["later"] = compare(
                {LAST: frame}, {LAST: receipt}, lock["selected"], "later"
            )
    summary["annual"] = compare(frames, receipts, lock["selected"], "annual")
    ref = parent["periods"]["expanded"]["stats"]["reference"]
    assert summary["annual"]["reference"]["stats"] == ref
    descriptive = stepwise(frames)
    persist("insample", descriptive)
    summary["insample"] = compare(frames, receipts, descriptive["selected"], "insample")
    items = [
        dict(
            period=label,
            rule=tag,
            **{k: v for k, v in q["stats"].items() if k not in ("monthly", "skips")},
        )
        for label, plans in summary.items()
        for tag, q in plans.items()
    ]
    write_csv("results", items)
    report = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "versions": versions,
        "vectorbt": parent["vectorbt"],
        "parent": o.sha(f.ROOT / "summary.json"),
        "periods": summary,
        "selected": lock["selected"],
        "insample": descriptive["selected"],
        "attempts": {
            "prior_half": lock["distinct"],
            "full_year": descriptive["distinct"],
        },
        "sources": {
            q.name: o.sha(q)
            for q in map(Path, (__file__, f.__file__, b.__file__, c.__file__))
        },
        "files": {
            q.name: o.sha(q)
            for q in [ROOT / "config.json", *sorted(ROOT.glob("okx82-*"))]
        },
        "training_eligible": cfg["training_eligible"],
        "production_eligible": False,
    }
    path = ROOT / "summary.json"
    report = json.loads(gzip.decompress(c.pack(report)))
    if path.exists():
        saved = json.loads(path.read_text())
        assert all(
            saved[k] == v for k, v in report.items() if k not in ("created_utc", "code")
        )
    else:
        path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    if sys.argv[1:] == ["evaluate"]:
        r.scoped(b.receive, complete=execute)()
    else:
        send(f.restore_marks(), f.restore())

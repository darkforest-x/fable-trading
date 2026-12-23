"""Compare original M1-D signals by net PnL, realized payoff and actual activity.

No exit, stop or risk input is changed. Only compare the signal-close space
to the average of the original two targets, using the same 1R reference.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from . import m1d_common_weeks as common
from . import m1d_turnover_pair as parent

e, w, r, o, rv = parent.e, parent.w, parent.r, parent.o, parent.rv
ROOT = parent.ROOT.parent / "exp-spike-m1d-profit-first-okx60-20261223-v1"
MODULE = "yoyo.research_workspace.spike_goal.m1d_profit_first"
SOURCES = (*common.PARENTS, parent)
EXTRA = ("split_room", "require_split", "allow_split")
LABELS = (*parent.LABELS, *EXTRA)
pay = r.scoped(rv.s.pay, MODULE=MODULE)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["sources"] == {
        m.ROOT.name: o.sha(m.ROOT / "summary.json") for m in SOURCES
    }
    assert cfg["summary"] == cfg["sources"][parent.ROOT.name]
    for m in SOURCES:
        prior = m.config()
        for k in ("risk", "controls", "costs", "dates_utc_exclusive", "gate"):
            assert cfg[k] == prior[k]
    assert cfg["fixed"] == parent.config()["fixed"]
    assert tuple(cfg["arms"]) == LABELS and tuple(cfg["paths"]) == EXTRA
    assert cfg["comparisons"] == list(
        dict.fromkeys([a for m in SOURCES for a in m.config()["arms"]] + list(EXTRA))
    )
    return cfg


def plan(close, stop, mid, lower, active, liquid, mode):
    """Use signal close and both known native targets at t. No later quote or MFE."""
    room = 2 * close - mid - lower >= 2 * (stop - close)
    if mode == 0:
        return active & room
    if mode == 1:
        return active & room & liquid
    if mode == 2:
        return active & (room | liquid)
    raise ValueError(mode)


def masks(paths, meta, saved):
    doc = w.feed.archived(parent.ROOT, "okx60-accounts.json.gz")
    assert doc["events"] == meta and doc["subbars"] == paths
    tags = {k: [] for k in paths}
    for m in SOURCES:
        archive = w.feed.archived(m.ROOT, "okx60-accounts.json.gz")
        assert archive["events"] == meta and archive["subbars"] == paths
        registered = set(m.config()["arms"])
        for k, labs in archive["record"]["gates"].items():
            for v in labs:
                if v in registered and v not in tags[k]:
                    tags[k].append(v)
    rows = {
        v["event"]: v
        for pair in rv.s.pairs().values()
        for item in pair
        for v in item[1][0]
        if v["event"] in paths
    }
    assert rows.keys() == tags.keys()
    data = []
    for k in paths:
        z = rows[k]
        flags = tags[k]
        assert z["t"] == meta[k]["t"] == z["entry_time"] - o.FIVE
        assert (
            z["side"] == -1
            and z["target"] == z["low"]
            and z["levels"] == [z["stop"], z["mid"], z["low"]]
        )
        assert z["close"] == paths[k][5] and z["high"] == paths[k][6]
        assert ("prior20" in flags) == ("prior20" in saved[k])
        data.append(
            [
                z["close"],
                z["stop"],
                z["mid"],
                z["low"],
                "unranked" in flags,
                "either" in flags,
            ]
        )
    script = """
import json,sys,numpy as np,vectorbt as vbt
from yoyo.research_workspace.spike_goal.m1d_profit_first import plan
x=np.asarray(json.load(sys.stdin),dtype=float).T
factory=vbt.IndicatorFactory(input_names=['close','stop','mid','lower','active','liquid'],param_names=['mode'],output_names=['ok'])
out=factory.from_apply_func(plan).run(*x[:4],*x[4:].astype(bool),mode=[0,1,2]).ok
print(json.dumps([vbt.__version__,out.to_numpy().tolist()]))
"""
    version, bits = json.loads(
        subprocess.check_output(
            [str(Path.home() / ".local/bin/vectorbt-python"), "-c", script],
            input=json.dumps(data).encode(),
        )
    )
    assert len(bits) == len(data) == len(paths)
    for k, vals, ok in zip(paths, data, bits):
        assert ok == [bool(plan(*vals, i)) for i in range(3)]
        tags[k].extend(tag for tag, passed in zip(EXTRA, ok) if passed)
    e.h.save(ROOT / "okx60-planned.json.gz", {k: v for k, v in zip(paths, data)})
    return version, tags, paths


def amounts(parts):
    """Scale actual admissions by the opening equity of each flat half-year."""
    factor = 1.0
    cash = []
    for part in parts:
        cash.extend((v["event"], v["net"] * factor) for v in part["all"]["accepted"])
        factor *= part["all"]["end"] / 1000
    assert abs(sum(v for _, v in cash) + 1000 - 1000 * factor) < 1e-6
    return cash


def stats(parts, group, info):
    money = amounts(parts)
    gain = [v for _, v in money if v > 0]
    loss = [-v for _, v in money if v < 0]
    a = group["all"]
    assert len(money) == a["trades"] and len(gain) == a["win"]
    net = sum(gain) - sum(loss)
    assert abs(a["net"] - net) < 1e-6
    avg_up = sum(gain) / len(gain) if gain else None
    avg_down = sum(loss) / len(loss) if loss else None
    months = 6 * len(parts)
    pnl = {}
    for k, v in money:
        month = info[k]["entry_time"] // 1000
        m = datetime.fromtimestamp(month, timezone.utc).strftime("%Y-%m")
        pnl[m] = pnl.get(m, 0.0) + v
    return {
        "signals": group["signals"],
        "trades": len(money),
        "wins": len(gain),
        "months": months,
        "months_entered": len(pnl),
        "per_month": len(money) / months,
        "gross": a["components"].get("gross", 0),
        "net": a["net"],
        "end": a["end"],
        "win_rate": a["win_rate"],
        "mean_win": avg_up,
        "mean_loss": avg_down,
        "payoff": avg_up / avg_down if avg_up and avg_down else None,
        "profit_factor": sum(gain) / sum(loss) if loss else None,
        "per_trade": net / len(money) if money else None,
        "max_dd": a["max_dd"],
        "matched": group["matched"]["net"],
        "random1": group["random1"]["net"],
        "random2": group["random2"]["net"],
        "fees": a["components"].get("fees", 0),
        "slippage": a["components"].get("friction", 0),
        "funding_cost": a["components"].get("funding", 0),
        "losing_months": sum(x < 0 for x in a["monthly"].values()),
    }


def best(table):
    allowed = [
        k
        for k, v in table.items()
        if k not in ("only_rank", "only_rising")
        and v["wins"] * 100 > v["trades"] * 65
        and v["net"] > 0
        and v["max_dd"] <= 0.35
    ]
    return max(
        allowed,
        key=lambda k: (table[k]["net"], table[k]["trades"], table[k]["payoff"] or 0),
        default=None,
    )


def stages(frames, gating):
    labels = config()["comparisons"]
    version, gates, _ = gating
    calc = r.scoped(e.h.summarize, ARMS=labels)
    checkpoints = {}
    groups = {}
    accounts = {}
    curves = {}
    keys = tuple(frames)
    assert len(keys) == 9 and frames[keys[3]][2][-1] == o.millis("2024-06-01")
    for label, subset in (("development", keys[:4]), ("later", keys[4:])):
        part = {n: frames[n] for n in subset}
        current = {k: gates[k] for f in part.values() for k in f[3]}
        result, record, batch, nav = r.scoped(w.evaluate, LABELS=labels)(
            part, (version, current, {})
        )
        for m in SOURCES:
            prior = w.feed.archived(m.ROOT, "okx60-accounts.json.gz")["record"][
                "accounts"
            ]
            for n in subset:
                for tag, values in prior[n].items():
                    assert values == record["accounts"][n][tag], (tag, n)
        groups.update(batch)
        accounts.update(record["accounts"])
        curves.update(nav)
        events = {v["event"]: v for n in subset for v in groups[n][0]}
        checkpoints[label] = {
            tag: stats([accounts[n][tag] for n in subset], result[tag], events)
            for tag in labels
        }
        if label == "development":
            winner = best(checkpoints[label])
            rv.v.seal(
                ROOT / "okx60-selection.json",
                {
                    "selected": winner,
                    "training_eligible": False,
                    "development": checkpoints[label],
                    "through": "2024-06-01T00:00:00Z",
                    "source": o.sha(Path(__file__)),
                    "config": o.sha(ROOT / "config.json"),
                },
            )
    for section, subset in (
        ("last_year", keys[-2:]),
        ("last_half", keys[-1:]),
        ("full", keys),
    ):
        result = calc(subset, groups, accounts, curves)
        events = {v["event"]: v for n in subset for v in groups[n][0]}
        checkpoints[section] = {
            tag: stats([accounts[n][tag] for n in subset], result[tag], events)
            for tag in labels
        }
    rv.v.seal(
        ROOT / "okx60-returns.json",
        {
            "development_choice": winner,
            "full_hindsight": best(checkpoints["full"]),
            "metrics": checkpoints,
        },
    )
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["period", "rule", *next(iter(checkpoints["full"].values()))])
    for name, rows in checkpoints.items():
        for tag in sorted(labels, key=lambda k: -rows[k]["net"]):
            writer.writerow([name, tag, *rows[tag].values()])
    value = out.getvalue().encode("utf-8-sig")
    csv_path = ROOT / "okx60-returns.csv"
    if csv_path.exists():
        assert csv_path.read_bytes() == value
    else:
        csv_path.write_bytes(value)
    combined = {
        "accounts": accounts,
        "gates": gates,
        "facts": {k: v for f in frames.values() for k, v in f[3].items()},
        "version": version,
    }
    return result, combined, groups, curves


def export(record, groups, total, tag, meta, family):
    for k in EXTRA:
        r.scoped(w.export, ROOT=ROOT)(record, groups, total, k, meta, family)


def settle(payload):
    proxy = SimpleNamespace(**dict(vars(w), evaluate=stages, export=export))
    r.scoped(
        e.settle,
        ROOT=ROOT,
        config=config,
        masks=masks,
        w=proxy,
        ARMS=config()["comparisons"],
        __file__=__file__,
    )(payload)


if __name__ == "__main__":
    if sys.argv[1:] == ["settle"]:
        settle(json.loads(gzip.decompress(sys.stdin.buffer.read())))
    else:
        config()
        pay(w.feed.fetch_slices(rv.s.pairs(), w.d.audit.base.History()))

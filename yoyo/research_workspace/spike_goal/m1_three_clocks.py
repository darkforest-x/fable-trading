"""First M15 triple with two independent confirmations on the same V3 sweep.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.m1_three_clocks
Reconcile the two pinned studies before reusing their exact native orders.
No historical TP, later wick, order result or control selects an observation.
"""

from __future__ import annotations

import gzip
import json
import platform
import subprocess
from collections import Counter
from datetime import datetime, timezone
from statistics import median

from . import m1_five_fifteen as direct
from . import m1a_missed as prior
from . import m1b_confirm as confirm
from .m1_family_charts import touch
from .m1a_check import local, pct
from .observe import QUARTER, sha

DIR = prior.DIR / "exp-spike-m1-three-clocks-okx26-20261223-v1"


def first_touch(q):
    """Restrict the M15 wick to the interval known at first activation."""
    assert q["clock"] == "15m" and q["model"] in direct.MODELS
    assert q["side"] == (1 if q["model"] == "M1-A" else -1)
    assert (
        q["edge_ms"]
        < q["origin"]
        < q["msb"]
        <= q["first_retest_ms"]
        <= q["plan_time"]
        < q["t"]
    )
    edge = q["mon_low" if q["side"] == 1 else "mon_high"]
    return touch(q["side"], edge, q["sweep_price"], q["first_retest_price"]) == "held"


def last(*events):
    """Arguments are in tie priority. Tied executions must be interchangeable."""
    chosen = max(events, key=lambda r: r["t"])
    for r in events:
        if r["t"] == chosen["t"]:
            for name in ("close", "entry", "entry_time", "levels", "skip"):
                assert r.get(name) == chosen.get(name), name
            assert list(map(tuple, r.get("exits", []))) == list(
                map(tuple, chosen.get("exits", []))
            )
    return chosen


def select(q, f, h):
    """Align nested origin bars and the unrounded stop encoding the sweep."""
    assert (q["clock"], f["clock"], h["clock"]) == ("15m", "5m", "1h")
    assert q["model"] in direct.MODELS and q["side"] == (
        1 if q["model"] == "M1-A" else -1
    )
    assert direct.key(q) == direct.key(f) and prior.sweep(q) == prior.sweep(h)
    for name in ("side", "model", "period", "mid", "target", "expires"):
        assert f[name] == q[name] == h[name], name
    return last(q, h, f)


def sources(config):
    q, h, meta = confirm.source(config)
    root = prior.DIR / config["direct"]
    assert sha(root / "summary.json") == config["direct_sha256"]
    book = json.loads((root / "summary.json").read_text())
    assert all(sha(root / name) == digest for name, digest in book["files"].items())
    for k in (
        "inputs",
        "versions",
        "costs",
        "windows",
        "skipped_symbol_batches",
        "minimum_stop",
        "risk",
    ):
        assert book["sources"][k] == meta[k]
    # Reconstruct every M5/M15 pair from the source feeds, including skips.
    cfg = json.loads((root / "config.json").read_text())
    assert cfg["manifest_sha256"] == config["manifest_sha256"]
    _, five, _ = direct.source(cfg)
    with gzip.open(root / "orders.json.gz") as stream:
        saved = json.load(stream)
    pairs = {a["event"]: (a, b) for a, b, _, _ in direct.pair(q, five)}
    assert len(pairs) == len(saved) == book["rows"]
    archived = {x["quarter"]["event"]: x for x in saved}
    assert archived.keys() == pairs.keys()
    for key, (a, b) in pairs.items():
        ref = archived[key]
        assert first_touch(a) == ref["15m"]
        for row, field in ((a, "quarter"), (b, "five")):
            assert json.loads(json.dumps(row, allow_nan=False)) == ref[field]
    meta["direct_inputs"] = {k: cfg[k] for k in ("m5", "feed_sha256", "capital_sha256")}
    return q, h, {k: b for k, (_, b) in pairs.items()}, meta


def assemble(q, h, partner, minimum):
    hourly = {x["event"]: x for x in h}
    assert len(hourly) == len(h)
    chosen = []
    baselines = {"15m+1H": [], "5m+15m": []}
    for a in q:
        if a["model"] not in direct.MODELS or not first_touch(a):
            continue
        f = partner.get(a["event"])
        b = hourly.get(a["other_event"])
        assert (b is None) == a["missed"]
        if b:
            assert (
                a["event"] == b["other_event"] and a["sweep_price"] == b["sweep_price"]
            )
            baselines["15m+1H"].append(last(a, b))
        if f:
            baselines["5m+15m"].append(last(a, f))
        if not (b and f):
            continue
        r = select(a, f, b)
        times = {x["clock"]: x["t"] for x in (f, a, b)}
        confirm.verify_order(r, max(times.values()), minimum)
        assert a["origin"] <= f["origin"] < a["origin"] + QUARTER
        assert b["origin"] <= a["origin"] < b["origin"] + prior.HOUR
        chosen.append(
            {
                "order": r,
                "times": times,
                "last": [c for c, t in times.items() if t == r["t"]],
                "events": {x["clock"]: x["event"] for x in (f, a, b)},
                "wait_from_first": (r["t"] - min(times.values())) // 60000,
                "wait_from_15m": (r["t"] - a["t"]) // 60000,
                "edge": a["mon_low" if a["side"] == 1 else "mon_high"],
                "sweep": a["sweep_price"],
                "retest": a["first_retest_price"],
                "msb": a["msb"],
                "retest_ms": a["first_retest_ms"],
            }
        )
    assert len({x["events"]["1h"] for x in chosen}) == len(chosen)
    return sorted(
        chosen, key=lambda x: (x["order"]["t"], x["order"]["symbol"])
    ), baselines


def detail(x):
    r = x["order"]
    return {
        "合约": r["symbol"],
        "纽约周一": r["week"],
        "型号": r["model"],
        "周一边界": x["edge"],
        "扫损极值": x["sweep"],
        "15m MSB确认（北京时间）": local(x["msb"]),
        "15m首次回踩极值": x["retest"],
        **{f"{k}首次确认（北京时间）": local(t) for k, t in x["times"].items()},
        "最后确认周期": "+".join(x["last"]),
        "首次到齐（北京时间）": local(r["t"]),
        "总等待分钟": x["wait_from_first"],
        "15m确认后再等分钟": x["wait_from_15m"],
        "模拟成交（北京时间）": local(r["entry_time"]) if "net_r" in r else "",
        "模拟成交价": r["entry"] if "net_r" in r else "",
        "未成交原因": r.get("skip", ""),
        "止损": r["stop"],
        "第一目标": r["mid"],
        "第二目标": r["target"],
        "毛收益": pct(r.get("gross_pct")),
        "手续费": pct(r.get("fees_pct")),
        "滑点": pct(r.get("friction_pct")),
        "资金费成本": pct(r.get("funding_pct")),
        "净收益": pct(r.get("net_pct")),
        "净R": r.get("net_r", ""),
        "随机对照净收益": pct(r.get("control", {}).get("net_pct")),
        **{f"{k}事件": v for k, v in x["events"].items()},
    }


def summarize(rows, model, group, period):
    s = prior.stats(rows)
    a, p, c = s["actual"], s["paired"], s["random"]

    def fmt(t, k):
        return pct(t[k] * (100 if k == "win" else 1)) if t["n"] else ""

    return {
        "型号": model,
        "分组": group,
        "区间": period,
        "信号": len(rows),
        "成交": a["n"],
        "净赢": a.get("wins", 0),
        "胜率": fmt(a, "win"),
        "平均毛收益": fmt(a, "gross_pct"),
        "平均净收益": fmt(a, "net_pct"),
        "净收益中位数": fmt(a, "median_pct"),
        "最差单笔": fmt(a, "loss_tail_pct"),
        "累计净R": a.get("total_r", ""),
        "平均净R": a.get("net_r", ""),
        "配对数": p["n"],
        "配对实测平均净收益": fmt(p, "net_pct"),
        "随机胜率": fmt(c, "win"),
        "随机平均净收益": fmt(c, "net_pct"),
        "配对净差95%区间（百分点）": " ~ ".join(
            f"{v:.5f}" for v in s["ci95"].get("delta_pct", [])
        ),
        "纽约周数": s["ci95"].get("weeks", 0),
        "同K歧义": a.get("ambiguous", 0),
        "不利顺序平均R": a.get("worst_path_r", ""),
        "到期腿数": a.get("expiry_legs", 0),
    }


def run():
    cfg = json.loads((DIR / "config.json").read_text())
    q, h, partner, meta = sources(cfg)
    rows, comparators = assemble(q, h, partner, meta["minimum_stop"])
    orders = [x["order"] for x in rows]
    groups = {
        "三周期": orders,
        **comparators,
        "仅1H最后确认": [x["order"] for x in rows if x["last"] == ["1h"]],
    }
    results = []
    stats = {}
    for model in (*direct.MODELS, "合计"):

        def keep(r, model=model):
            return model == "合计" or r["model"] == model

        part = [x for x in rows if keep(x["order"])]
        stats[model] = {
            **prior.stats([x["order"] for x in part]),
            "initial_15m": sum(
                first_touch(a) for a in q if a["model"] in direct.MODELS and keep(a)
            ),
            "last": dict(Counter("+".join(x["last"]) for x in part)),
            "median_minutes_after_m15": median(x["wait_from_15m"] for x in part),
        }
        for name, batch in groups.items():
            for phase, interval in [
                (None, "全期"),
                ("preceding", "2025-12至2026-05"),
                ("primary", "2026-06至2026-11"),
            ]:
                subset = [
                    r for r in batch if keep(r) and (not phase or r["period"] == phase)
                ]
                results.append(summarize(subset, model, name, interval))
    direct.write(DIR / "cohorts.csv", results)
    direct.write(DIR / "signals.csv", [detail(x) for x in rows])
    raw = json.dumps(
        rows, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()
    (DIR / "orders.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    manifest = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "sources": meta,
        "groups": stats,
        "files": {
            n: sha(DIR / n)
            for n in ("signals.csv", "orders.json.gz", "cohorts.csv", "config.json")
        },
        "training_eligible": False,
        "production_eligible": False,
    }
    (DIR / "summary.json").write_text(
        json.dumps(manifest, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    )
    print(len(rows), "events in", len(results), "groups")


if __name__ == "__main__":
    run()

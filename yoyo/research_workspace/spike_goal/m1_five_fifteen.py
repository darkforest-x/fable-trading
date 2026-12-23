"""Pair the independently evaluated M5 V3 stream with the native M15 stream.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.m1_five_fifteen
Unlike a normal M5 desktop view with an auxiliary M15 feed, the pinned M5
experiment uses actual five-minute structure and five-minute retests.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import platform
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from statistics import median

import numpy as np

from . import m1_family_receipts as family
from . import m1a_missed as prior
from . import m1b_confirm as confirmed
from .m1_family_charts import touch
from .m1a_check import local, pct
from .m1a_replay import audit
from .observe import FIVE, PERIODS, QUARTER, ROOT, sha

DIR = prior.DIR / "exp-spike-m1-five-fifteen-okx26-20261223-v1"
MODELS = ("M1-A", "M1-B")
TIMES = {"5m_first": "5m先确认", "same": "同时确认", "15m_first": "15m先确认"}
TAGS = {
    "all": "全部同型",
    "15m": "15m首次三触",
    "5m": "5m首次三触",
    "both": "双方首次三触",
}


def source(config):
    q, _, meta = confirmed.source(config)
    quarter, qcap = prior.get("15m")
    base = prior.DIR / config["m5"]
    files = []
    for suffix, key in (("", "feed_sha256"), ("-capital", "capital_sha256")):
        path = base / f"okx26-week-five{suffix}.json.gz"
        assert sha(path) == config[key]
        with gzip.open(path) as stream:
            files.append(json.load(stream))
    feed, cap = files
    assert config["feed_sha256"] in cap["engine"]["inputs"]
    assert cap["engine"]["versions"] == meta["versions"]
    assert feed["native"]["engines"] == quarter["sources"]["engines"]
    assert (
        feed["symbols"] == quarter["symbols"] and feed["symbols"][1:] == meta["symbols"]
    )
    assert prior.calendar(feed) == prior.calendar(quarter)
    assert feed["minimum_stop"] == meta["minimum_stop"]
    assert cap["costs"] == meta["costs"] and cap["risk"] == meta["risk"]
    btc = feed["symbols"][0]
    for k, bounds in PERIODS.items():
        assert tuple(feed["windows"][k]) == tuple(cap["periods"][k]["window"]) == bounds

        def hashes(book, period):
            return {
                s: v["ohlc_sha256"]
                for s, v in book["periods"][period]["instruments"].items()
                if s != btc
            }

        assert hashes(cap, k) == hashes(qcap, k)
    # The direct M5 archive includes the two remaining M5 closes after the
    # last complete quarter-hour. Respect its own archived cutoff.
    batches = []
    for b in feed["batches"]:
        if b["period"] in PERIODS:
            assert (
                b["cutoff"] <= b["until"] < min(b["expires"], PERIODS[b["period"]][1])
            )
            batches.append(dict(b, cutoff=b["until"]))
    five = family._events({"batches": batches}, "5m")
    family._attach(five, cap)
    meta.update(
        m5_native=feed["native"],
        m5_verified=feed["validation"]["verified"],
        m5_counts=dict(Counter(x["model"] for x in five if x["symbol"] != btc)),
    )
    return q, [x for x in five if x["symbol"] != btc], meta


def key(r):
    return (
        r["symbol"],
        r["week"],
        r["model"],
        r["side"],
        r["origin"] // QUARTER,
        r["stop"],
    )


def pair(q, five):
    """One order per exact sweep. An initial observation is not a pending fill."""

    def indexed(rows):
        take = [r for r in rows if r["model"] in MODELS]
        idx = {key(r): r for r in take}
        assert len(idx) == len(take)
        return idx

    qs, fs = indexed(q), indexed(five)
    for k in sorted(qs.keys() & fs.keys()):
        a, b = qs[k], fs[k]
        assert a["clock"] == "15m" and b["clock"] == "5m"
        for field in ("mid", "target", "expires", "period", "week_start", "week_end"):
            assert a[field] == b[field], field
        assert a["origin"] <= b["origin"] < a["origin"] + QUARTER
        assert a["t"] % QUARTER == 0 and b["t"] % FIVE == 0
        if a["t"] == b["t"]:
            assert all(
                a.get(f) == b.get(f)
                for f in ("close", "entry", "entry_time", "levels", "exits")
            )
        timing = (
            "5m_first"
            if b["t"] < a["t"]
            else "same"
            if a["t"] == b["t"]
            else "15m_first"
        )
        order = b if b["t"] > a["t"] else a
        yield a, b, timing, order


def window(r):
    return r["symbol"], r["origin"], r["t"]


def valid(bars, left, end):
    return (
        bars is not None
        and bars.shape == ((end - left) // FIVE, 5)
        and np.array_equal(bars[:, 0], np.arange(left, end, FIVE))
        and np.isfinite(bars).all()
        and (bars[:, 3] > 0).all()
        and (bars[:, 3] <= np.minimum(bars[:, 1], bars[:, 4])).all()
        and (bars[:, 2] >= np.maximum(bars[:, 1], bars[:, 4])).all()
    )


def load(pairs):
    """Read only matched sweep-through-decision windows, without persisting OHLC."""
    wanted = {window(r) for _, r, _, _ in pairs}
    client = audit.base.History()

    def read(symbol):
        local_data = []
        for root in (
            "data/kline_fetched",
            "data/crypto/market/kline_deep_5m",
            "data/kline_preholdout_okx_5m",
        ):
            for path in sorted(
                (ROOT / root).glob(f"okx_{symbol.split('-')[0]}_USDT_SWAP_5m_*.csv")
            ):
                local_data.append(
                    np.loadtxt(path, delimiter=",", skiprows=1, usecols=range(5))
                )
        found = {}
        for sym, lft, end in sorted(wanted):
            if sym != symbol:
                continue
            for arr in local_data:
                i, j = arr[:, 0].searchsorted([lft, end])
                if valid(arr[i:j], lft, end):
                    found[sym, lft, end] = ("local5", arr[i:j].copy())
                    break
            else:
                found[sym, lft, end] = (
                    "okx5",
                    audit.okx_intraday(client, sym, lft, end, 5),
                )
        return found

    with ThreadPoolExecutor(5) as workers:
        return {
            k: v
            for block in workers.map(read, sorted({k[0] for k in wanted}))
            for k, v in block.items()
        }


def classify(q, b, bars):
    """Extrema run from the MSB close to the initial plan candle inclusive."""
    _, left, end = window(b)
    assert valid(bars, left, end)
    side = b["side"]
    edge = q["mon_low" if side == 1 else "mon_high"]
    col = 3 if side == 1 else 2
    sweep = bars[0, col]
    assert (
        sweep == q["sweep_price"]
        and sweep * (0.9985 if side == 1 else 1.0015) == b["stop"]
    )
    assert (
        q["edge_ms"]
        < q["origin"]
        < q["msb"]
        <= q["first_retest_ms"]
        <= q["plan_time"]
        < q["t"]
    )
    assert left < b["msb"] <= b["plan_time"] < end
    start = (b["msb"] - left) // FIVE
    last = (b["plan_time"] - left) // FIVE
    assert bars[start, 0] == b["msb"] and bars[last, 0] == b["plan_time"]
    assert bars[-1, 4] == b["close"] and bars[last, 4] == b["reference"]
    i = int(np.argmin(side * bars[start : last + 1, col])) + start
    wick = float(bars[i, col])
    return {
        "15m": touch(side, edge, sweep, q["first_retest_price"]) == "held",
        "5m": touch(side, edge, sweep, wick) == "held",
        "wick_ms": int(bars[i, 0]),
        "wick_price": wick,
        "edge": edge,
        "prefix_sha256": hashlib.sha256(
            bars.astype("<f8", copy=False).tobytes()
        ).hexdigest(),
    }


def build(pairs, cache, minimum):
    out = []
    for q, b, timing, r in pairs:
        confirmed.verify_order(r, max(q["t"], b["t"]), minimum)
        provider, bars = cache[window(b)]
        flags = classify(q, b, bars)
        out.append(
            {
                "quarter": q,
                "five": b,
                "timing": timing,
                "trigger": r["clock"],
                "wait": abs(q["t"] - b["t"]) // 60000,
                "provider": provider,
                **flags,
            }
        )
    return sorted(out, key=lambda x: (order(x)["t"], order(x)["symbol"]))


def order(x):
    return x["quarter" if x["trigger"] == "15m" else "five"]


def belongs(x, tag):
    if tag == "all":
        return True
    if tag == "both":
        return x["15m"] and x["5m"]
    return x[tag]


def detail(x):
    q, b, r = x["quarter"], x["five"], order(x)
    return {
        "合约": r["symbol"],
        "纽约周一": r["week"],
        "型号": r["model"],
        "确认顺序": TIMES[x["timing"]],
        "等待分钟": x["wait"],
        "5m首次三触": "是" if x["5m"] else "否",
        "15m首次三触": "是" if x["15m"] else "否",
        "周一边界": x["edge"],
        "扫损极值": q["sweep_price"],
        "5m首次回踩": x["wick_price"],
        "15m首次回踩": q["first_retest_price"],
        "5m首次确认（北京时间）": local(b["t"]),
        "15m首次确认（北京时间）": local(q["t"]),
        "双确认（北京时间）": local(r["t"]),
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
        "5m事件": b["event"],
        "15m事件": q["event"],
    }


def cohort(rows, model, tag, phase, timing):
    sel = [
        x
        for x in rows
        if x["quarter"]["model"] == model
        and belongs(x, tag)
        and (phase == "full" or x["quarter"]["period"] == phase)
        and (timing == "all" or x["timing"] == timing)
    ]
    s = prior.stats([order(x) for x in sel])
    real, pair, ctrl = s["actual"], s["paired"], s["random"]

    def metric(values, key):
        return pct(values[key] * (100 if key == "win" else 1)) if values["n"] else ""

    def interval(key):
        return " ~ ".join(f"{v:.5f}" for v in s["ci95"].get(key, []))

    return {
        "型号": model,
        "筛选": TAGS[tag],
        "区间": {
            "full": "全期",
            "preceding": "2025-12至2026-05",
            "primary": "2026-06至2026-11",
        }[phase],
        "顺序": TIMES.get(timing, "全部"),
        "信号": len(sel),
        "成交": real["n"],
        "净赢": real.get("wins", 0),
        "胜率": metric(real, "win"),
        "平均毛收益": metric(real, "gross_pct"),
        "平均净收益": metric(real, "net_pct"),
        "净收益中位数": metric(real, "median_pct"),
        "净R合计": real.get("total_r", ""),
        "单笔最差": metric(real, "loss_tail_pct"),
        "等待分钟中位数": median(x["wait"] for x in sel) if sel else "",
        "配对数": pair["n"],
        "配对实测平均净收益": metric(pair, "net_pct"),
        "随机胜率": metric(ctrl, "win"),
        "随机平均净收益": metric(ctrl, "net_pct"),
        "配对净差95%区间（百分点）": interval("delta_pct"),
        "配对实测95%区间（%）": interval("net_pct"),
        "纽约周数": s["ci95"].get("weeks", 0),
        "同K歧义": real.get("ambiguous", 0),
        "不利顺序平均R": real.get("worst_path_r", ""),
        "到期腿数": real.get("expiry_legs", 0),
    }


def write(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(cache=None):
    cfg = json.loads((DIR / "config.json").read_text())
    q, f, meta = source(cfg)
    pairs = list(pair(q, f))
    rows = build(
        pairs, cache if cache is not None else load(pairs), meta["minimum_stop"]
    )
    summary = [
        cohort(rows, model, tag, phase, timing)
        for model in MODELS
        for tag in TAGS
        for phase in ("full", *PERIODS)
        for timing in ("all", *TIMES)
    ]
    write(DIR / "cohorts.csv", summary)
    write(DIR / "pairs.csv", [detail(x) for x in rows])
    for tag in ("15m", "5m"):
        write(DIR / f"triple_{tag}.csv", [detail(x) for x in rows if x[tag]])
    raw = json.dumps(
        rows, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()
    (DIR / "orders.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    names = (
        "config.json",
        "pairs.csv",
        "triple_15m.csv",
        "triple_5m.csv",
        "cohorts.csv",
        "orders.json.gz",
    )
    result = {
        "code": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "sources": meta,
        "prefix_sources": dict(Counter(x["provider"] for x in rows)),
        "skip": dict(Counter(order(x)["skip"] for x in rows if "skip" in order(x))),
        "rows": len(rows),
        "full": [x for x in summary if x["区间"] == "全期" and x["顺序"] == "全部"],
        "files": {name: sha(DIR / name) for name in names},
        "training_eligible": False,
        "production_eligible": False,
    }
    (DIR / "summary.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )
    print(len(rows), result["prefix_sources"], result["skip"])


if __name__ == "__main__":
    run()

"""Verify the image set and export a readable ledger without a second price replay.

Run .venv/bin/python -m yoyo.research_workspace.spike_goal.m1a_check OUTDIR CHARTDIR
after m1a_missed. Only the two readable CSVs and the verification receipt are new.
"""

from __future__ import annotations

import ast
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from PIL import Image

from .observe import sha


def table(p):
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def local(v):
    return (
        datetime.fromtimestamp(int(v) / 1000, timezone(timedelta(hours=8))).strftime(
            "%Y-%m-%d %H:%M"
        )
        if v
        else ""
    )


def pct(x):
    return f"{float(x):.5f}%" if x not in (None, "") else ""


def review(out, folder):
    summary = json.loads((out / "summary.json").read_text())
    assert all(sha(out / file) == digest for file, digest in summary["files"].items())
    events = table(out / "events.csv")
    q = {r["event"]: r for r in events if r["clock"] == "15m"}

    def key(r):
        return r["symbol"], r["week"], int(r["origin"]) // 3600000, Decimal(r["stop"])

    h = {key(r) for r in events if r["clock"] == "1h"}
    assert len(q) + len(h) == len(events)
    labels = table(out / "charts.csv")
    assert len(labels) == len(q) and {r["event"] for r in labels} == set(q)
    images = {r["image"] for r in labels if r["image"]}
    assert images == {f.name for f in folder.glob("*.png")}
    assert len(images) == sum(bool(r["image"]) for r in labels)
    assert {r["event"]: r["image"] for r in table(folder / "index.csv")} == {
        r["event"]: r["image"] for r in labels if r["image"]
    }
    verified = Counter()
    rows = []
    for r in labels:
        a = q[r["event"]]
        miss = key(a) not in h
        assert str(miss) == r["missed"] == a["missed"]
        assert a["net_pct"] == r["net_pct"] and r["original_ms"] == a["t"]
        assert (Decimal(r["peak"]) * 100 > Decimal(r["signal_price"]) * 103) == bool(
            r["image"]
        )
        exits = ast.literal_eval(a["exits"]) if a["exits"] else []
        control = ast.literal_eval(a["control"]) if a["control"] else {}
        if r["image"]:
            assert r["image"].startswith("H1miss_" if miss else "Both_")
            with Image.open(folder / r["image"]) as image:
                assert (
                    image.format == "PNG"
                    and image.width >= 1800
                    and image.height >= 1000
                )
                image.verify()
            if miss:
                verified["missed_images"] += 1
                if exits:
                    verified["filled"] += 1
                    verified["net_negative"] += int(float(a["net_pct"]) < 0)
                    verified["net_above_3"] += int(float(a["net_pct"]) > 3)
                    verified["peak_bar_after_exit"] += int(
                        int(r["peak_ms"]) >= max(x[0] for x in exits)
                    )
        rows.append(
            {
                "合约": a["symbol"],
                "纽约周一": r["week"],
                "1H漏掉同次M1-A": "是" if miss else "否",
                "1H整周无M1-A": "是" if a["week_missed"] == "True" else "否",
                "1H同低点报M1-C": "是" if a["hour_c"] == "True" else "否",
                "扫低K开盘（北京时间）": local(r["sweep_ms"]),
                "扫低价": r["sweep_low"],
                "周一低": r["mon_low"],
                "周一高": r["mon_high"],
                "MSB": r["msb"],
                "MSB收盘确认（北京时间）": local(r["confirm_ms"]),
                "首次可见（北京时间）": local(a["t"]),
                "首次计划参考价": a["reference"],
                "首次评分": a["score"],
                "模拟入场（北京时间）": local(a["entry_time"]) if exits else "",
                "模拟成交价": a["entry"] if exits else "",
                "未成交原因": {
                    "insufficient_room": "空间不足",
                    "next_quote/insufficient_room": "下次报价空间不足",
                    "stale_retest": "回踩信号过期",
                    "": "",
                }[a["skip"]],
                "最终离场（北京时间）": local(max(x[0] for x in exits))
                if exits
                else "",
                "毛收益": pct(a["gross_pct"]),
                "手续费": pct(a["fees_pct"]),
                "滑点": pct(a["friction_pct"]),
                "资金费成本": pct(a["funding_pct"]),
                "回测净收益": pct(a["net_pct"]),
                "净R": round(float(a["net_r"]), 5) if exits else "",
                "随机对照均值": pct(control.get("net_pct")),
                "历史图回踩确认（北京时间）": local(r["signal_ms"]),
                "图上确认价": r["signal_price"],
                "图上TP": pct(r["tp_pct"]),
                "峰值": r["peak"],
                "峰值K开盘（北京时间）": local(r["peak_ms"]),
                "截图文件": r["image"],
            }
        )
    selected = [r for r in rows if r["1H漏掉同次M1-A"] == "是"]
    assert len(selected) == summary["groups"]["miss"]["full"]["signals"]

    def save(file, items):
        with file.open("w", encoding="utf-8-sig", newline="") as stream:
            w = csv.DictWriter(stream, fieldnames=items[0].keys(), lineterminator="\n")
            w.writeheader()
            w.writerows(items)

    save(out / "missed.csv", selected)
    save(folder / "截图索引.csv", [r for r in rows if r["截图文件"]])
    verified.update(verified_png=len(images), missed_rows=len(selected))
    result = {
        "verified": dict(verified),
        "missed_sha256": sha(out / "missed.csv"),
        "index_sha256": sha(folder / "截图索引.csv"),
        "source_sha256": sha(out / "summary.json"),
    }
    (out / "checks.json").write_text(json.dumps(result, indent=2) + "\n")
    return verified


if __name__ == "__main__":
    print(review(Path(sys.argv[1]), Path(sys.argv[2])))

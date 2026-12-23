"""Join archived executions to independent retrospective desktop labels.

Run after m1_family_charts. Maintain one denominator for chart membership and
another for executed trades. The first wick is available at the native signal,
whereas final retests, TP, cross-clock absences and matched returns are ex post.
"""

from __future__ import annotations

import argparse
import gzip
import json
import subprocess
from collections import Counter
from pathlib import Path

from . import m1_family_charts as cc
from . import m1_family_receipts as receipts
from .m1a_check import local, pct
from .m1a_missed import stats, write_rows
from .observe import sha


def subgroups(rows):
    yield "全部", rows
    yield "另一周期漏同型", [x for x in rows if x["missed"]]
    yield "另一周期无同向M1", [x for x in rows if not x["other_model"]]
    yield "两周期同型", [x for x in rows if not x["missed"]]
    yield "另一周期整周无同型", [x for x in rows if x["week_missed"]]
    yield "首次信号三触", [x for x in rows if x["first_touch"] == "held"]
    yield (
        "首次三触且另一周期漏同型",
        [x for x in rows if x["first_touch"] == "held" and x["missed"]],
    )
    yield "首次非三触", [x for x in rows if x["first_touch"] != "held"]
    yield "图上TP超3%", [x for x in rows if x["image"]]
    shown = [x for x in rows if x["image"] and x["chart_touch"] == "held"]
    yield "图上TP超3%且三触", shown
    yield "图上三触且另一周期漏同型", [x for x in shown if x["missed"]]
    yield "图上三触且另一周期无同向M1", [x for x in shown if not x["other_model"]]
    yield "图上三触且两周期同型", [x for x in shown if not x["missed"]]
    yield "图上三触且确认收回周一边界", [x for x in shown if x["chart_reclaimed"]]
    yield "图上三触且首次也三触", [x for x in shown if x["first_touch"] == "held"]
    yield "图上三触但首次未满足", [x for x in shown if x["first_touch"] != "held"]
    if rows and rows[0]["model"] == "M1-D":
        for flag, desc in [(False, "标准D"), (True, "区间外整理观察D")]:
            part = [x for x in rows if x["review_d"] == flag]
            yield desc, part
            yield desc + "且另一周期漏同型", [x for x in part if x["missed"]]


def metrics(rows):
    s = stats(rows)
    a, p, r = s["actual"], s["paired"], s["random"]

    def ci(name):
        v = s["ci95"].get(name)
        return f"{v[0]:.5f} ~ {v[1]:.5f}" if v else ""

    def percentage(obj, key):
        return pct(obj[key] * (100 if key == "win" else 1)) if obj["n"] else ""

    return {
        "信号": len(rows),
        "成交": a["n"],
        "未成交": len(rows) - a["n"],
        "净赢": a.get("wins", 0),
        "胜率": percentage(a, "win"),
        "平均毛收益": percentage(a, "gross_pct"),
        "平均净收益": percentage(a, "net_pct"),
        "净收益中位数": percentage(a, "median_pct"),
        "累计独立R": a.get("total_r", ""),
        "平均净R": a.get("net_r", ""),
        "最差单笔": percentage(a, "loss_tail_pct"),
        "平均手续费": percentage(a, "fees_pct"),
        "平均滑点": percentage(a, "friction_pct"),
        "平均资金费成本": percentage(a, "funding_pct"),
        "有随机对照成交": p["n"],
        "配对实测胜率": percentage(p, "win"),
        "随机胜率": percentage(r, "win"),
        "配对实测平均净收益": percentage(p, "net_pct"),
        "随机平均净收益": percentage(r, "net_pct"),
        "配对净差（百分点）": round(p["net_pct"] - r["net_pct"], 6) if p["n"] else "",
        "配对差95%区间（百分点）": ci("delta_pct"),
        "配对净收益95%区间（%）": ci("net_pct"),
        "周簇数": s["ci95"].get("weeks", 0),
        "同K歧义": a.get("ambiguous", 0),
        "不利顺序平均R": a.get("worst_path_r", ""),
        "到期腿数": a.get("expiry_legs", 0),
        "另一周期漏同型": sum(x["missed"] for x in rows),
        "另一周期无同向M1": sum(not x["other_model"] for x in rows),
        "另一周期整周无同型": sum(x["week_missed"] for x in rows),
        "TP超3%截图": sum(bool(x["image"]) for x in rows),
    }


def overview(records):
    for clock, name in cc.CLOCKS.items():
        for model in (*cc.MODELS, "全部M1"):
            rows = [
                r
                for r in records
                if r["clock"] == clock and (model == "全部M1" or r["model"] == model)
            ]
            for group, subset in subgroups(rows):
                for half, interval in [
                    (None, "全期"),
                    ("preceding", "2025-12至2026-05"),
                    ("primary", "2026-06至2026-11"),
                ]:
                    part = [r for r in subset if half is None or r["period"] == half]
                    yield {
                        "周期": name,
                        "型号": model,
                        "分组": group,
                        "区间": interval,
                        **metrics(part),
                    }


def detail(r):
    def yn(x):
        return "是" if x else "否"

    invalid = r["native_peak_before_entry"]
    labels = {
        "inside": "未回到周一边界",
        "new_extreme": "突破扫损极值",
        "equal_extreme": "持平扫损极值",
        "held": "三触",
    }
    return {
        "合约": r["symbol"],
        "纽约周一": r["week"],
        "周期": cc.CLOCKS[r["clock"]],
        "型号": r["model"],
        "方向": "多" if r["side"] == 1 else "空",
        "另一周期漏同型": yn(r["missed"]),
        "另一周期同次型号": r["other_model"] or "无",
        "另一周期同型首次可见（北京时间）": local(r["other_time"]),
        "另一周期整周无同型": yn(r["week_missed"]),
        "首次信号形态": labels[r["first_touch"]],
        "历史图形态": labels[r["chart_touch"]],
        "图上回踩更新": yn(r["updated"]),
        "首次确认收回周一边界": yn(r["first_reclaimed"]),
        "历史图确认收回周一边界": yn(r["chart_reclaimed"]),
        "周一高": r["mon_high"],
        "周一低": r["mon_low"],
        "定边（北京时间）": local(r["edge_ms"]),
        "扫损K开盘（北京时间）": local(r["origin"]),
        "扫损极值": r["sweep_price"],
        "MSB": r["msb_price"],
        "MSB确认（北京时间）": local(r["msb"]),
        "首次回踩（北京时间）": local(r["first_retest_ms"]),
        "首次回踩极值": r["first_retest_price"],
        "首次可见（北京时间）": local(r["t"]),
        "首次评分": r["score"],
        "首次参考价": r["reference"],
        "模拟成交（北京时间）": local(r.get("entry_time") if "net_pct" in r else None),
        "模拟成交价": r.get("entry", "") if "net_pct" in r else "",
        "未成交原因": r.get("skip", ""),
        "毛收益": pct(r.get("gross_pct")),
        "手续费": pct(r.get("fees_pct")),
        "滑点": pct(r.get("friction_pct")),
        "资金费成本": pct(r.get("funding_pct")),
        "净收益": pct(r.get("net_pct")),
        "净R": r.get("net_r", ""),
        "随机对照净收益": pct(r.get("control", {}).get("net_pct")),
        "历史图回踩（北京时间）": local(r["retest_ms"]),
        "历史图回踩极值": r["retest_price"],
        "图上确认价": r["signal_price"],
        "图上评分": r["chart_score"],
        "图上TP有利幅度": "" if invalid else pct(r["tp_pct"]),
        "图上极值": "" if invalid else r["peak"],
        "极值K开盘（北京时间）": "" if invalid else local(r["peak_ms"]),
        "原标注极值早于入场": yn(invalid),
        "异常原标注幅度": pct(r["native_tp_pct"]) if invalid else "",
        "异常原标注极值时间（北京时间）": local(r["native_peak_ms"]) if invalid else "",
        "D型区间外整理观察": yn(r["review_d"]) if r["model"] == "M1-D" else "",
        "截图相对路径": r["image"],
        "事件": r["event"],
    }


def join(root):
    q, h, meta = receipts.study()
    groups = cc.groups()
    labels = {}
    for sym, left, _ in groups:
        for item in json.loads((root / ".labels" / f"{sym}_{left}.json").read_text()):
            key = item["clock"], item["event"]
            if key in labels:
                raise ValueError(key)
            labels[key] = item
    orig = cc.original()
    for r in q + h:
        a = labels.pop((r["clock"], r["event"]))
        a["chart_score"] = a.pop("score")
        a["msb_price"] = a.pop("msb")
        for k in r.keys() & a.keys():
            if r[k] != a[k]:
                raise ValueError((r["event"], k, r[k], a[k]))
        r.update(a)
        if r["clock"] == "15m" and r["model"] == "M1-A":
            saved = orig[r["event"]]
            if (
                str(r["missed"]) != saved["missed"]
                or str(r.get("net_pct", "")) != saved["net_pct"]
            ):
                raise ValueError("Changed M1-A attribution")
    if labels:
        raise ValueError("Unmatched labels")
    return sorted(
        q + h, key=lambda r: (r["clock"], r["model"], r["origin"], r["symbol"])
    ), meta


def generate(root, out):
    rows, meta = join(root)
    shown = [r for r in rows if r["image"]]
    invalid = [r for r in rows if r["native_peak_before_entry"]]
    if any(r["image"] or r["clock"] != "1h" for r in invalid):
        raise ValueError("Unexpected pre-entry target")
    subset = [
        r
        for r in shown
        if r["model"] == "M1-A" and r["clock"] == "15m" and r["chart_touch"] == "held"
    ]
    if {Path(r["image"]).name for r in subset} != set(cc.old_subset(root)):
        raise ValueError("Three-touch mismatch")
    mainfiles = {
        str(p.relative_to(root))
        for clock in cc.CLOCKS.values()
        for p in (root / clock).rglob("*.png")
    }
    if mainfiles != {r["image"] for r in shown} or len(mainfiles) != len(shown):
        raise ValueError("Incorrect PNG membership")
    print(
        "Verified",
        len(rows),
        "signals,",
        len(shown),
        "images,",
        len(subset),
        "prior three-touch",
    )
    for r in shown:
        r["png_sha256"] = sha(root / r["image"])
    records = list(overview(rows))
    write_rows(out / "cohorts.csv", records)
    write_rows(root / "分组统计.csv", records)
    write_rows(root / "全部信号.csv", [detail(r) for r in rows])
    write_rows(root / "截图索引.csv", [detail(r) for r in shown])
    if invalid:
        write_rows(root / "1H周末异常.csv", [detail(r) for r in invalid])
    write_rows(
        root / cc.SUBSET / "三触明细.csv",
        [dict(detail(r), 截图相对路径=Path(r["image"]).name) for r in subset],
    )
    for c in cc.CLOCKS.values():
        for m in cc.MODELS:
            group = [r for r in shown if cc.CLOCKS[r["clock"]] == c and r["model"] == m]
            write_rows(
                root / c / m / "截图索引.csv",
                [dict(detail(r), 截图相对路径=Path(r["image"]).name) for r in group],
            )
    payload = json.dumps(
        rows, separators=(",", ":"), sort_keys=True, allow_nan=False
    ).encode()
    (out / "receipts.json.gz").write_bytes(gzip.compress(payload, mtime=0))
    meta.update(
        code=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        signal_counts_by_source=dict(Counter(r["source"] for r in rows)),
        quarter_count=sum(r["clock"] == "15m" for r in rows),
        hourly_count=sum(r["clock"] == "1h" for r in rows),
        images=len(shown),
        pre_entry_extremes=len(invalid),
        pre_entry_above_cutoff=sum(
            cc.qualifies(r["side"], r["signal_price"], r["native_peak"])
            for r in invalid
        ),
        unique_images=len({r["png_sha256"] for r in shown}),
        image_counts=dict(
            Counter(cc.CLOCKS[r["clock"]] + "/" + r["model"] for r in shown)
        ),
        prior_three_touch=len(subset),
        prior_updated=sum(r["updated"] for r in subset),
        prior_three_touch_missed=sum(r["missed"] for r in subset),
        prior_three_touch_h1_relabelled=dict(
            Counter(
                r["other_model"] for r in subset if r["missed"] and r["other_model"]
            )
        ),
        original_touch_counts=dict(
            Counter(
                r["chart_touch"]
                for r in shown
                if r["model"] == "M1-A" and r["clock"] == "15m"
            )
        ),
        full=[
            r
            for r in records
            if r["区间"] == "全期"
            and r["分组"]
            in (
                "全部",
                "另一周期漏同型",
                "首次信号三触",
                "图上TP超3%且三触",
                "图上三触且另一周期漏同型",
            )
        ],
        files={
            f: sha(out / f) for f in ("cohorts.csv", "receipts.json.gz", "config.json")
        },
        training_eligible=False,
        production_eligible=False,
    )
    (out / "summary.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=cc.FOLDER)
    parser.add_argument("--out", type=Path, default=cc.EXPERIMENT)
    args = parser.parse_args()
    generate(args.root, args.out)

"""Observe 5m price paths of sealed OKX26 M3 fills without simulating any new exit.

Use the prior 24h Nautilus ledger, the already matched controls and the first
visible radar box. Levels are diagnostic price landmarks only. Do not resolve
same-bar order. Run with nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_m3_excursions DIR
"""
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import platform
import subprocess
import sys

import numpy as np
import pandas as pd

from . import mac_v6_m3_check as prior

base = prior.study
SOURCE = base.p.ROOT / "exp-spike-mac-v6-m3-entries-okx26-20261221-v1/okx26-m3-entries.json.gz"
FIVE = base.o.FIVE
SIZE = base.DAY // FIVE
EPS = 1e-12


def first(mask):
    """One-based closed bar number or None for an unobserved level."""
    return int(mask.argmax()) + 1 if mask.any() else None


def order(a, b):
    if a is None:
        return "neither" if b is None else "adverse"
    if b is None or a < b:
        return "favorable"
    return "adverse" if a > b else "same"


def window(stamps, values, fill):
    """Signed fractional excursions after the fill, excluding its completed 5m bar."""
    t, side, px = fill["time"], fill["side"], fill["price"]
    i = int(stamps.searchsorted(t))
    assert side in (-1, 1) and fill["exit_time"] == t + base.DAY
    sub = slice(i + 1, i + 1 + SIZE)
    assert np.array_equal(stamps[sub], t + FIVE * np.arange(1, SIZE + 1))
    assert stamps[i] == t and abs(values[i, 2] / px - 1) <= EPS
    assert abs(values[i + SIZE, 2] / fill["exit_price"] - 1) <= EPS
    high, low, close = (side * (values[sub] / px - 1)).T
    good, bad = (high, -low) if side == 1 else (low, -high)
    return good, bad, close, stamps[sub] % base.o.QUARTER == 0


def observe(path, net, geom):
    """Path labels only. Extremes include zero at execution. No future decisions."""
    good, bad, close, quarter = path
    up, down = first(good >= .02 - EPS), first(bad >= .01 - EPS)
    mfe, mae = max(0., good.max()), max(0., bad.max())
    fm = int(good.argmax()) + 1 if mfe else 0
    am = int(bad.argmax()) + 1 if mae else 0
    out = dict(mfe=mfe, mae=mae, fm=fm, am=am, gross=close[-1], net=net, up=up,
               down=down, order=order(up, down), extremes=order(fm, am),
               before_up=None if not up else max(0., bad[:up-1].max(initial=0.)),
               through_up=None if not up else max(0., bad[:up].max()),
               after_up_red=bool(up and net < 0))
    if geom is None:
        return out
    neck, extension = geom
    # Copy relative distances to matched paths, never borrow their own future geometry.
    if neck > EPS:
        out["wick"] = first(bad >= neck - EPS)
        out["reclaim"] = first(quarter & (close < -neck - EPS))
        out["wick_order"] = order(up, out["wick"])
        out["close_order"] = order(up, out["reclaim"])
    if extension > EPS:
        out["ext"] = first(good >= extension - EPS)
        if neck > EPS:
            out["ext_order"] = order(out["ext"], out["reclaim"])
    return out


def geometry(boxes, side, price):
    """Positive distances mean original neckline behind and extension ahead."""
    if len(boxes) != 1:
        return None
    neck, target = next(iter(boxes))
    return side * (1 - neck / price), side * (target / price - 1)


def groups(data, radar):
    watches = {(b["period"], w["event"]): w for b in radar["batches"] for w in b["watches"]}
    by_entry = defaultdict(list)
    for e in data["events"]:
        if e["complete"] and e["stage"] in ("break", "pullback"):
            arm = "monday" if e["arm"] == "V3" else "structure"
            by_entry[e["symbol"], e["period"], arm, e["stage"], e["side"], e["time"]].append(e)
    for key, events in sorted(by_entry.items()):
        symbol, period, arm, stage, side, t = key
        boxes = set()
        for e in events:
            w = watches[period, e["event"]]
            assert w["t"] == e["visible"] <= t - FIVE and w["symbol"] == symbol
            assert w["side"] == side and e["controls"] == events[0]["controls"]
            neck = w["box"]["high" if side == 1 else "low"]
            assert w["stages"][0]["level"] == neck
            boxes.add((neck, w["box"]["u1618" if side == 1 else "l1618"]))
        yield key, events, boxes


def build(data, radar):
    ledger = prior.check(data)
    grouped = defaultdict(list)
    for key, events, boxes in groups(data, radar):
        grouped[key[0]].append((key, events, boxes))
    results = []
    for symbol, vals in grouped.items():
        info = data["instruments"][symbol]
        frame, digest = base.c.bars(symbol, info["start"], data["windows"]["recent"][1])
        assert info["ohlc"] == digest and info["bars"] == len(frame)
        stamps = frame.index.as_unit("ms").asi8
        values = frame[["high", "low", "close"]].to_numpy()
        for (_, period, arm, stage, side, t), events, boxes in vals:
            price = ledger[symbol, side, t]["price"]
            geom = geometry(boxes, side, price)
            clocks = [t, *events[0]["controls"]]
            labels = []
            for stamp in clocks:
                fill = ledger[symbol, side, stamp]
                obs = observe(window(stamps, values, fill), fill["net"], geom)
                assert abs(obs["gross"] - fill["gross"]) < EPS
                labels.append(obs)
            results.append(dict(symbol=symbol, period=period, arm=arm, stage=stage,
                                side=side, time=t, price=price, clocks=clocks, geom=geom,
                                events=[e["event"] for e in events], labels=labels))
    return results


def summarize(rows):
    """Quantiles and counts on paths, never additive account outcomes."""
    def quant(seq):
        if not seq:
            return None
        return dict(zip(("p25", "p50", "p75", "p90", "max", "mean"),
                        [*np.percentile(seq, [25, 50, 75, 90]), max(seq), np.mean(seq)]))

    def values(k, sample=rows):
        return [r[k] for r in sample if r.get(k) is not None]

    counts = {}
    for k in ("order", "extremes", "wick_order", "close_order", "ext_order"):
        seq = values(k)
        counts[k] = {v: seq.count(v) for v in ("favorable", "adverse", "same", "neither")}
    return dict(n=len(rows), counts=counts, winners=sum(r["net"] > 0 for r in rows),
                up_hits=len(values("up")), down=len(values("down")), ext=len(values("ext")),
                ext_eligible=sum("ext" in r for r in rows), red=sum(values("after_up_red")),
                winning_mae=quant(values("mae", [r for r in rows if r["net"] > 0])),
                **{k: quant(values(k)) for k in ("mfe", "mae", "fm", "am", "gross", "net",
                                                  "before_up", "through_up", "up")})


def summaries(rows):
    buckets = defaultdict(list)
    for r in rows:
        for period in ([r["period"], "year"] if r["period"] != "recent" else ["recent"]):
            buckets[f'{period}/{r["arm"]}/{r["stage"]}/{r["side"]}'].append(r["labels"])
    out = {}
    for key, labels in buckets.items():
        pairs = [x for x in labels if len(x) == 3]
        out[key] = dict(all=summarize([x[0] for x in labels]), paired=summarize([x[0] for x in pairs]),
                        random=summarize([r for x in pairs for r in x[1:]]))
    return out


def main(root):
    out = root / "okx26-m3-excursions.json.gz"
    if out.exists():
        raise FileExistsError(out)
    data = base.p.archive(SOURCE, prior.SHA)
    radar, _ = base.inputs()
    rows = build(data, radar)
    summary = summaries(rows)
    for stage, n1, n2 in [("break", 607, 793), ("pullback", 121, 134)]:
        for side, n in [(1, n1), (-1, n2)]:
            assert summary[f"year/structure/{stage}/{side}"]["all"]["n"] == n
    obj = dict(created=datetime.now(timezone.utc).isoformat(), source=prior.SHA,
               radar=base.INPUTS["hour-cloud/okx26-hour-cloud"], instruments=data["instruments"],
               commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
               versions=[platform.python_version(), np.__version__, pd.__version__],
               script=base.o.sha(Path(__file__)), windows=data["windows"], rows=rows, summary=summary)
    with out.open("xb") as f:
        f.write(base.c.pack(obj))
    print(len(rows), out.stat().st_size, base.o.sha(out))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

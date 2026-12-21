"""Index existing OKX radar tickets and observed M3 stages for Playbook study notes.

Forecasts are never reconstructed. A 24h path is a post-entry price label even
when the original native exit occurs earlier or later. Use only the source
receipts for P&L. Reproduce with nautilus-python -m yoyo.research_workspace.spike_goal.playbook_paths DIR
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import platform
import subprocess
import sys

import numpy as np
import pandas as pd

from . import mac_v6_m3_excursions as path

base = path.base
RADAR = "exp-spike-radar-range-okx26-20261219-v1/okx26-radar-capital.json.gz"
PREV = "exp-spike-mac-v6-m3-excursions-okx26-20261221-v1/okx26-m3-excursions.json.gz"
HASHES = {RADAR: "be2d17b3f5c693cd1f60188c0593a148153487c1e0f44a87125ae8f2d075c1a1",
          PREV: "76bf073dd611fa07d67429b943f6dfb3acb0b424d23ebbf56e0fad1e4368099e"}


def metrics(xs):
    """Describe nominal returns from the original receipts and independent 24h price labels."""
    if not xs:
        return dict(n=0)
    net = np.array([x["net"] for x in xs])
    pos, neg = net[net > 0], -net[net < 0]
    valid = [x for x in xs if x.get("mfe") is not None]
    def med(k):
        return np.median([x[k] for x in valid]) if valid else None
    return dict(n=len(xs), paths=len(valid), wins=len(pos), win=len(pos)/len(xs),
                payoff=pos.mean()/neg.mean() if len(pos) and len(neg) else None,
                pf=pos.sum()/neg.sum() if len(neg) else None, net=net.mean(),
                gross=np.mean([x["gross"] for x in xs]), worst=net.min(),
                mfe=med("mfe"), mae=med("mae"), up=sum(x["up"] is not None for x in valid),
                first=sum(x["order"] == "favorable" for x in valid),
                red=sum(x["after_up_red"] for x in valid) if all(x["after_up_red"] is not None for x in valid) else None,
                wick_before=Counter(x["touch_order"] for x in valid if "touch_order" in x))


def group(rows):
    matched = [r for r in rows if len(r["labels"]) == 3]
    aligned = [r for r in matched if all(x.get("mfe") is not None for x in r["labels"])]
    return dict(all=metrics([r["labels"][0] for r in rows]),
                paired=metrics([r["labels"][0] for r in matched]),
                random=metrics([x for r in matched for x in r["labels"][1:]]),
                path_paired=metrics([r["labels"][0] for r in aligned]),
                path_random=metrics([x for r in aligned for x in r["labels"][1:]]),
                account=Counter(r["account"] for r in rows))


def stage_mark(r, lookup):
    if r["stage"] == "break":
        return ("M3-A" if r["side"] == 1 else "M3-B"), None
    first = [next(x for x in lookup[r["period"], e]["stages"] if x["stage"] == "retest")
             for e in r["events"]]
    assert all(x["t"] == r["time"] - path.FIVE and x["target"] == 0 for x in first)
    unique = {(x["model"], x["stop"]) for x in first}
    return next(iter(unique)) if len(unique) == 1 else ("mixed", None)


def ticket_label(t, stamps, values, right):
    factor = t["risk"] / t["price"]
    gross = np.mean([l["gross"] for l in t["legs"]]) * factor
    net = t["net_r"] * factor
    assert abs(net - np.mean([l["net"] for l in t["legs"]])*factor) < path.EPS
    out = dict(net=net, gross=gross)
    end = t["time"] + base.DAY
    i = int(stamps.searchsorted(t["time"]))
    assert stamps[i] == t["time"] and abs(values[i, 2]/t["price"]-1) < path.EPS
    if end <= right:
        sub = path.window(stamps, values, dict(t, exit_time=end, exit_price=values[i+288, 2]))
        label = path.observe(sub, net, None)
        # Do not interpret a native exit as a fixed-horizon giveback.
        for k in ("mfe", "mae", "fm", "am", "up", "down", "order"):
            out[k] = label[k]
        out["after_up_red"] = None
    return out


def source_tickets(data):
    result = defaultdict(list)
    for period, batch in data["periods"].items():
        flags = {}
        for arm, groups in batch["accounts"].items():
            book = groups["all"]
            flags.update(book["skips"])
            flags.update({r["event"]: "accepted" for r in book["accepted"]})
        draws = defaultdict(dict)
        for t in batch["tickets"]:
            assert t["draw"] not in draws[t["event"]]
            draws[t["event"]][t["draw"]] = t
        for event, items in draws.items():
            t = items[0]
            assert set(items) == set(range(t["matches"] + 1))
            arm = event.split("/")[0]
            result[t["symbol"]].append((period, arm, flags[event], [items[j] for j in sorted(items)]))
    return result


def make_rows(prev, radar, watches):
    others = source_tickets(radar)
    paths = defaultdict(list)
    for r in prev["rows"]:
        if r["period"] != "recent":
            paths[r["symbol"]].append(r)
    out = []
    for symbol, info in prev["instruments"].items():
        frame, digest = base.c.bars(symbol, info["start"], prev["windows"]["recent"][1])
        assert digest == info["ohlc"]
        stamps = frame.index.as_unit("ms").asi8
        values = frame[["high", "low", "close"]].to_numpy()
        rv = base.c.clock(stamps, values[:, 2])[:, 2]
        def bucket(time):
            i = int(stamps.searchsorted(time))
            assert stamps[i] == time and rv[i] >= 0
            return "low" if rv[i] < 2 else "high"
        for r in paths[symbol]:
            code, wick = stage_mark(r, watches)
            dist = None if wick is None else r["side"] * (1 - wick / r["price"])
            if dist is not None and dist > path.EPS:
                for stamp, label in zip(r["clocks"], r["labels"]):
                    i = int(stamps.searchsorted(stamp))
                    px = values[i, 2]
                    bad = -r["side"] * (values[i+1:i+289, int(r["side"] == 1)]/px - 1)
                    label["touch_order"] = path.order(label["up"], path.first(bad >= dist-path.EPS))
            out.append(dict(r, code=code, wick=wick, account="unallocated", vol=bucket(r["time"])))
        for period, arm, flag, items in others[symbol]:
            t = items[0]
            right = prev["windows"][period][1]
            assert radar["periods"][period]["window"] == prev["windows"][period]
            labels = [ticket_label(a, stamps, values, right) for a in items]
            assert all(a["side"] == t["side"] and a["symbol"] == symbol for a in items)
            out.append(dict(symbol=symbol, code=t["model"], stage="plan", side=t["side"], arm=arm,
                            period=period, time=t["time"], price=t["price"], stop=t["stop"],
                            targets=t["targets"], exits=[[l["exit_time"], l["exit_price"]] for l in t["legs"]],
                            labels=labels, account=flag, events=[t["event"]], vol=bucket(t["time"])))
    assert sum(r["stage"] == "plan" for r in out) == 2164
    return out


def buckets(rows):
    grouped = defaultdict(list)
    for r in rows:
        codes = [r["code"]]
        if r["stage"] != "plan":
            codes.append("long" if r["side"] == 1 else "short")
        for code in codes:
            key = (code, r["arm"], r["stage"])
            for label in ("year", r["period"], r["vol"]):
                grouped["/".join((*key, label))].append(r)
    return {key: group(xs) for key, xs in grouped.items()}


def main(root):
    out = root / "okx26-playbook-paths.json.gz"
    if out.exists():
        raise FileExistsError(out)
    prev, radar = [base.p.archive(base.p.ROOT / k, HASHES[k]) for k in (PREV, RADAR)]
    data, _ = base.inputs()
    watches = {(b["period"], w["event"]): w for b in data["batches"] for w in b["watches"]}
    rows = make_rows(prev, radar, watches)
    obj = dict(created=datetime.now(timezone.utc).isoformat(), inputs=HASHES, script=base.o.sha(Path(__file__)),
               commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
               versions=[platform.python_version(), np.__version__, pd.__version__],
               summary=buckets(rows), rows=rows)
    with out.open("xb") as f:
        f.write(base.c.pack(obj))
    print(len(rows), out.stat().st_size, base.o.sha(out))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

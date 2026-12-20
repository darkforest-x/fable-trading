"""Check sibling chronology using immutable finer bars, never replay a fill.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_minute_order <directory>
The registered ETH one-minute archive and provisional local two-minute files
have separate evidence grades. Do not reconstruct minutes from coarser bars.
"""
from collections import Counter, defaultdict
import json
from math import isfinite
from pathlib import Path
import plistlib
import sqlite3
import subprocess
import sys

from . import mac_v6_sibling_order as prior

m = prior.m
SOURCE = m.p.ROOT/"exp-spike-mac-v6-sibling-order-okx26-20261220-v1"/"okx26-mac-v6-sibling-order.json.gz"
SHA = "688027cceba527d604766587685dd7927579ccb3cae585002b41f118fadda999"
MINUTE, FIVE = 60000, m.o.FIVE
ETH = "ETH-USDT-SWAP"
ARCHIVE = "data/crypto/market/kline_lowtf_20260922"
FILE = "okx_ETH_USDT_SWAP_1m_1402560.csv"


def eth_source():
    """Check the registered location and metadata without hashing external data."""
    root = m.o.ROOT
    catalog = json.loads((root/"data/crypto/_catalog/external_locations.json").read_text())
    entry = catalog["datasets"][ARCHIVE]
    path = root/ARCHIVE/FILE
    info = plistlib.loads(subprocess.check_output(["diskutil", "info", "-plist", entry["mount"]]))
    assert info["DiskUUID"] == entry["partition_uuid"]
    assert path.resolve(strict=True) == Path(entry["target"])/FILE
    expected, = [r for r in map(json.loads, (root/entry["manifest"]).read_text().splitlines()) if r["path"] == FILE]
    assert expected["bytes"] == path.stat().st_size and expected["mtime_ns"] == path.stat().st_mtime_ns
    return path


def validate(bar):
    """All internal price tuples are open, low, high, close, as in the M5 archive."""
    op, lo, hi, close = bar
    if not (all(isfinite(v) and v > 0 for v in bar) and lo <= op <= hi and lo <= close <= hi):
        raise ValueError("Invalid trade range")
    return bar


def read(path, wanted, step):
    """Retain only requested opening stamps and original prices, without interpolating."""
    rows = {}
    stat = path.stat()
    with path.open() as stream:
        assert stream.readline().strip().split(",")[:5] == ["ts", "open", "high", "low", "close"]
        first = last = None
        count = 0
        for line in stream:
            at = int(line.partition(",")[0])
            if at % step or (last is not None and last >= at):
                raise ValueError("Nonmonotonic or misaligned timestamp")
            if first is None:
                first = at
            last = at
            count += 1
            if at in wanted:
                _, op, hi, lo, close = line.split(",", 5)[:5]
                rows[at] = validate(list(map(float, [op, lo, hi, close])))
    assert path.stat().st_mtime_ns == stat.st_mtime_ns and path.stat().st_size == stat.st_size
    return rows, dict(file=str(path.relative_to(m.o.ROOT)), size=stat.st_size, mtime_ns=stat.st_mtime_ns,
                      first=first, last=last, count=count, step=step)


def window(at, step):
    """One M5 or an aligned M10 for two-minute files. The latter has one straddling bar."""
    assert at % FIVE == 0 and step in (MINUTE, 2*MINUTE)
    width = 5*step
    start = (at-FIVE)//width*width
    return start, start+width


def reference(symbol, left, end):
    path = m.o.RUNTIME/"full-history"/(symbol+".sqlite3")
    with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as db:
        rows = db.execute("SELECT t,o,l,h,c FROM candles WHERE period='5m' AND t>=? AND t<? ORDER BY t",
                          (left, end)).fetchall()
    assert [r[0] for r in rows] == list(range(left, end, FIVE))
    return {r[0]: validate(list(r[1:])) for r in rows}


def aggregate(rows):
    return [rows[0][0], min(r[1] for r in rows), max(r[2] for r in rows), rows[-1][3]]


def compatible(coarse, fine, step):
    """Reconcile the joint window and check the containment of overlapping subranges."""
    if aggregate(list(coarse.values())) != aggregate(list(fine.values())):
        return False
    for src, width, other, other_width in ((coarse, FIVE, fine, step), (fine, step, coarse, FIVE)):
        for start, (op, lo, hi, close) in src.items():
            end = start+width
            overlap = [b for t, b in other.items() if t < end and t+other_width > start]
            if not overlap:
                return False
            if min(b[1] for b in overlap) > lo or max(b[2] for b in overlap) < hi:
                return False
            if not (overlap[0][1] <= op <= overlap[0][2] and overlap[-1][1] <= close <= overlap[-1][2]):
                return False
    return True


def order(q, rows, step):
    """Compare possible and guaranteed touch buckets, without guessing intrabucket order.

    A crossing edge bucket contributes only possibilities unless an observed
    in-window endpoint proves the touch. Strict temporal separation is required.
    """
    at, side = q["time"], q["side"]
    target, protection = q["targets"][0], q["protected_fill"]
    assert side in (-1, 1) and side*(target-protection) > 0
    possible, certain = (dict(target=[], protection=[]) for _ in range(2))
    for t, bar in sorted(rows.items()):
        if t >= at or t+step <= at-FIVE:
            continue
        op, lo, hi, close = validate(bar)
        best, worst = (hi, lo) if side == 1 else (lo, hi)
        for key, level, sign, extreme in (("target", target, side, best), ("protection", protection, -side, worst)):
            if sign*(extreme-level) < 0:
                continue
            possible[key].append(t)
            if (at-FIVE <= t and t+step <= at or
                    at-FIVE <= t and sign*(op-level) >= 0 or
                    t+step <= at and sign*(close-level) >= 0):
                certain[key].append(t)
    if not all(possible.values()):
        status = "inconsistent"
    elif max(possible["protection"]) < min(possible["target"]):
        status = "only_before"
    elif all(certain.values()) and max(certain["protection"]) > min(certain["target"]):
        status = "after"
    else:
        status = "undetermined"
    return dict(status=status, possible=possible, certain=certain)


def inspect(q, rows, step):
    at = q["time"]
    left, end = window(at, step)
    times = list(range(left, end, step))
    if not all(t in rows for t in times):
        return dict(status="missing", absent=[t for t in times if t not in rows])
    coarse = reference(q["symbol"], left, end)
    fine = {t: rows[t] for t in times}
    data = dict(coarse=coarse, fine=fine)
    if coarse[at-FIVE] != q["bar"] or not compatible(coarse, fine, step):
        return dict(data, status="inconsistent")
    return dict(data, **order(q, fine, step))


def main(root):
    target = root/"okx26-mac-v6-minute-order.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(SOURCE, SHA)
    assert prior.SHA in old["inputs"] and old["sources"][Path(prior.__file__).name] == m.o.sha(Path(prior.__file__))
    result = {k: old[k] for k in ("risk", "versions", "windows", "keys", "locked", "costs")}
    result.update(inputs=[*old["inputs"], SHA], sources={**old["sources"], Path(__file__).name: m.o.sha(Path(__file__))})
    grouped, metadata, events = defaultdict(dict), {}, []
    for name, period in old["periods"].items():
        for label, clock in period.items():
            for event, q in clock["records"].items():
                if not q["unresolved"] or q["alternative"]:
                    continue
                key = (q["time"], q["side"], tuple(q["targets"]), q["protected_fill"], tuple(q["bar"]))
                orders = grouped[q["symbol"]]
                item = orders.setdefault(key, dict(evidence=q, members=[]))
                amounts = {k: a["amounts"][event] for k, a in clock["accounts"].items() if event in a["missing"]}
                assert amounts
                item["members"].append(dict(name=name, label=label, event=event, amounts=amounts))
    for symbol, cases in sorted(grouped.items()):
        primary = symbol == ETH
        step = MINUTE if primary else 2*MINUTE
        path = eth_source() if primary else m.o.ROOT/"data/kline_fetched"/("okx_"+symbol.replace("-", "_")+"_2m_86499.csv")
        rows = {}
        if path.is_file():
            wanted = {t for key in cases for t in range(*window(key[0], step), step)}
            rows, metadata[symbol] = read(path, wanted, step)
        else:
            metadata[symbol] = dict(unavailable=str(path.relative_to(m.o.ROOT)))
        for item in cases.values():
            label = "registered_1m" if primary else "provisional_2m"
            info = inspect(item["evidence"], rows, step)
            events.append(dict(item, grade=label, **info))
    counts = Counter(e["status"] for e in events)
    result.update(metadata=metadata, events=events, counts=dict(counts))
    print(len(events), sum(len(e["members"]) for e in events), counts, flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

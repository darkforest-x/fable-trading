"""Conditional unit checks for archived Mac single-miss evidence.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_contract_units <directory>
Snapshot labels are dates of historical studies, never point-in-time warranty.
Candle volume and missed-entry outcomes are diagnostic only.
"""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import sqlite3
import sys

from . import mac_v6_single_miss as miss

m = miss.m
INPUT = m.p.ROOT/"exp-spike-mac-v6-single-miss-okx26-20261221-v1"/"okx26-mac-v6-single-miss.json.gz"
PIN = "5bf9b038afaa78c194087987f54225d205ca205a297c917f536e2ef5db39892b"
SOURCES = {
    "2026-09-22": ("exp-ma-morphology-top20-20260922-v1/inputs/raw/instruments.json",
                   "741d09cd9ceb0fbb827801c1873ce5eaa3487c2c6305c44f19d8c352377b385a"),
    "2026-10-21": ("exp-eth-h1-gainers-mfe16-20261021-v1/inputs/instruments_swap_20261021.json",
                   "c1afbba2443c1b33a89c5712fe4018af4bed741d879d0c4be59f921054521486"),
    "2026-10-31": ("exp-top20-1618-short-marks-20261031-v1/instruments.json",
                   "4b315cd1de2b43cdbe79515ea484d38081924f1d58304cce80b590a4db5f7538"),
}
FIELDS = ("instId", "state", "instType", "ctType", "settleCcy", "ctValCcy", "ctVal",
          "ctMult", "tickSz", "lotSz", "minSz", "maxMktSz", "listTime")
HOUR = 3600000


def dec(x):
    v = Decimal(str(x))
    if not v.is_finite() or v <= 0:
        raise ValueError("Expected a finite positive observation")
    return v


def read_tables(symbols):
    tables = {}
    for day, (relative, digest) in SOURCES.items():
        data = (m.p.ROOT/relative).read_bytes()
        assert sha256(data).hexdigest() == digest
        source = json.loads(data)
        assert str(source["code"]) == "0"
        rows = tables[day] = {}
        for v in source["data"]:
            symbol = v["instId"]
            if symbol in symbols:
                assert symbol not in rows
                rows[symbol] = {k: v[k] for k in FIELDS}
    return tables


def terms(tables, symbol, stamp):
    """Never fill an earlier date with a later snapshot or skip backwards over an absence."""
    day = datetime.fromtimestamp(stamp/1000, timezone.utc).date().isoformat()
    name = max((d for d in tables if d < day), default=None)
    if name is None:
        return dict(state="no_prior_date")
    v = tables[name].get(symbol)
    if not v:
        return dict(state="not_listed_in_snapshot", snapshot=name)
    if (v["instId"] != symbol or v["state"] != "live" or v["instType"] != "SWAP" or
            v["ctType"] != "linear" or v["settleCcy"] != "USDT" or v["ctValCcy"] != symbol.split("-")[0]
            or int(v["listTime"]) > stamp or dec(v["ctMult"]) != 1):
        return dict(state="unsupported_terms", snapshot=name)
    return dict(state="conditional", snapshot=name)


def compare(bar, units, joint, contract):
    """Use gross quantities in the original entry candle, with no lot or price rounding."""
    v, face, tick = dec(bar["vol"]), dec(contract["ctVal"]), dec(contract["tickSz"])
    supply = v*face
    entry, total = dec(units), dec(joint)
    if total < entry:
        raise ValueError("Combined demand cannot be smaller than the entry")
    off = [f for f in ("open", "high", "low", "close") if dec(bar[f]) % tick != 0]
    return dict(face=contract["ctVal"], raw=bar["vol"], tick_conflicts=off,
                entry_units=float(entry), total_units=float(total), full_bar_units=float(supply),
                entry_ratio=float(entry/supply), joint_ratio=float(total/supply),
                entry_excess=entry > supply, joint_excess=total > supply)


def hour(records, hourly, start):
    """Audit the hour from an exact M5 grid, preserving gaps and discrepancies."""
    if not hourly or [r[0] for r in records] != list(range(start, start+HOUR, m.o.FIVE)):
        return "incomplete"
    ohlc = records[0][1], max(r[2] for r in records), min(r[3] for r in records), records[-1][4]
    if ohlc != tuple(hourly[:4]):
        return "price_difference"
    if sum(Decimal(str(r[5])) for r in records) != Decimal(str(hourly[4])):
        return "volume_difference"
    return "agree"


def verify_hour(symbol, bar):
    stamp = bar["start"]
    start = stamp - stamp % HOUR
    path = m.o.RUNTIME/"full-history"/(symbol+".sqlite3")
    with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as db:
        rows = db.execute("SELECT t,o,h,l,c,v FROM candles WHERE period='5m' AND t>=? AND t<? ORDER BY t",
                          (start, start+HOUR)).fetchall()
        ref = db.execute("SELECT o,h,l,c,v FROM candles WHERE period='1H' AND t=?", (start,)).fetchone()
    assert tuple(bar[f] for f in ("start", "open", "high", "low", "close", "vol")) in rows
    return dict(state=hour(rows, ref, start), start=start, hourly=ref, digest=sha256(m.c.pack(rows)).hexdigest())


def audit(group, raw, label, key, tables, checks):
    positions = {o["event"]: o for o in group["base"]["orders"]}
    entries = {}
    for bucket in raw["accounts"][label][key]["rows"]:
        for k, part, units, price in bucket["parts"]:
            if part != -1:
                continue
            order = positions[k]
            rec = raw["records"][label][k]
            symbol, j = rec["symbol"], str(bucket["j"])
            assert symbol == bucket["symbol"] and price == rec["entry"] and units == order["units"]
            assert k not in entries and rec["i"] == order["i"] == int(j)-1
            bar = raw["prices"][symbol][j]
            assert rec["after"]["time"] == bar["start"]
            tag = symbol+"/"+j
            if tag not in checks:
                checks[tag] = verify_hour(symbol, bar)
            row = entries[k] = dict(bar=tag, time=bar["start"], symbol=symbol,
                                    **terms(tables, symbol, bar["start"]))
            if row["state"] == "conditional":
                contract = tables[row["snapshot"]][symbol]
                row.update(compare(bar, units, bucket["quantity"], contract))
                assert isclose(row["joint_ratio"]*float(contract["ctVal"]), bucket["minimum"])
                if label == "all":
                    ref = group["execution"][k]
                    assert ref["quantity"] == units and ref["volume"] == bar["vol"]
                    assert ref["required_per_unit"] == bucket["minimum"]
    assert len(positions) == len(entries) == group["base"]["trades"] and positions.keys() == entries.keys()
    return dict(entries=entries, states=dict(Counter(r["state"] for r in entries.values())),
                off_tick=[k for k, v in entries.items() if v.get("tick_conflicts")],
                entry_excess=[k for k, v in entries.items() if v.get("entry_excess")],
                joint_excess=[k for k, v in entries.items() if v.get("joint_excess")])


def main(root):
    target = root/"okx26-mac-v6-contract-units.json.gz"
    if target.exists():
        raise FileExistsError(target)
    source = m.p.archive(INPUT, PIN)
    cache = m.p.archive(miss.VOL, miss.HASH)
    assert miss.HASH in source["inputs"]
    for k in ("risk", "versions", "costs", "keys", "locked"):
        assert source[k] == cache[k]
    assert source["window"] == cache["windows"]["recent"]
    raw = cache["periods"]["recent"]
    tables = read_tables(set(raw["prices"]))
    checks, output = {}, {}
    for label, group in source["accounts"].items():
        output[label] = {key: audit(v, raw, label, key, tables, checks) for key, v in group.items()}
    shared = set.intersection(*(set(source["summary"][key]["lost"]) for key in source["hindsight"]))
    focus = {}
    for key in source["keys"]:
        group = output["all"][key]
        focus[key] = dict(entry_excess=sorted(shared.intersection(group["entry_excess"])),
                          excess_and_lost=sorted(set(source["summary"][key]["lost"]).intersection(group["entry_excess"])))
        print(key, group["states"], len(group["entry_excess"]), len(group["joint_excess"]), flush=True)
    result = {k: source[k] for k in ("window", "risk", "versions", "costs", "keys", "locked", "hindsight")}
    result.update(inputs=[PIN, miss.HASH], files=SOURCES, tables=tables, checks=checks, accounts=output,
                  shared=sorted(shared), focus=focus, sources={Path(f).name: m.o.sha(Path(f))
                                                            for f in (__file__, miss.__file__, miss.volume.__file__)})
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

"""Bounded, read-only first-sighting check for one preregistered M15 close.

.venv/bin/python -m yoyo.research_workspace.spike_goal.m1d_first_seen
Only public OKX exchange bars, the hash-pinned research Swift bridge, and
a one-shot research receipt. Never write candles, desk state or forward logs.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np

from . import m1d_clock_check as m
from .m1a_replay import audit

o, r, h = m.o, m.replay, m.h
ROOT = m.ROOT.parent / "exp-spike-m1d-first-seen-okx26-20261223-v1"
SIGNAL = ROOT / "first-seen.json"


def now():
    return time.time_ns() // 1_000_000


def ms(iso):
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


def config():
    cfg = json.loads((ROOT / "config.json").read_text())
    assert cfg["parent_hash"] == o.sha(m.ROOT / "summary.json")
    assert cfg["symbols"] == m.prior("inputs")["periods"]["first"]["symbols"]
    retry = json.loads((ROOT / "next-cut.json").read_text())
    assert retry["config"] == o.sha(ROOT / "config.json")
    assert retry["failure"] == o.sha(ROOT / "failed-cut.json")
    previous = ms(cfg["observed_close_utc"])
    failed = json.loads((ROOT / "failed-cut.json").read_text())
    assert ms(failed["close"]) == previous and failed["status"] == "missing_observation"
    assert previous < ms(retry["registered_utc"]) < ms(retry["observed_close_utc"])
    cfg.update(retry)
    cut = ms(cfg["observed_close_utc"])
    assert cut == previous + o.QUARTER
    assert cut % o.QUARTER == 0 and ms(cfg["registered_utc"]) < cut
    return cfg, cut


def wait_until(clock):
    while (left := clock - now()) > 0:
        time.sleep(left / 1000)


def write_once(path, record):
    with path.open("x", encoding="utf-8") as f:
        json.dump(record, f, indent=2, allow_nan=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())


def validate_clock(cut, start, received, decision, deadline):
    if not cut <= start <= received <= decision < min(deadline, cut + o.FIVE):
        raise ValueError("Observation must precede the next close")


def historical(client, s, k, a, b):
    x, source = h.data.api(client, s, k, a, b)
    if x.size == 0:
        raise ValueError("No confirmed bars yet")
    h.data.check(x, a, b, h.data.STEPS[k])
    return x, source


def closed_update(client, s, a, b):
    if now() < b:
        raise ValueError("Attempted to consume an unclosed bar")
    started = now()
    while now() < b + o.FIVE:
        try:
            x, _ = historical(client, s, "5m", a, b)
            return s, x, started, now()
        except (ValueError, AssertionError, OSError):
            if now() >= b + o.FIVE:
                raise
            time.sleep(1)
    raise ValueError("Closed bar was not confirmed before the next quote")


def warm(client, pool, symbols, desk, cut):
    """Cover the full elapsed NY week, ending strictly before the target bar."""
    week = desk.week_window(cut)
    start = week["start"]
    first = h.earlier.capacity.warm_starts(start)
    upto = min(cut - o.FIVE, (now() // o.FIVE - 1) * o.FIVE)
    if start >= upto or now() >= cut:
        raise ValueError("Missing pre-close preparation window")

    def one(key):
        s, k = key
        end = upto if k == "5m" else first["5m"]
        return key, historical(client, s, k, first[k], end)

    book = dict(pool.map(one, [(s, k) for s in symbols for k in first]))
    return book, week, upto


def append(book, pool, client, symbols, until, cut):
    times = {}

    def read(s):
        return closed_update(client, s, until, cut)

    for s, x, started, received in pool.map(read, symbols):
        previous, url = book[s, "5m"]
        assert int(previous[-1, 0]) + o.FIVE == int(x[0, 0]) == until
        book[s, "5m"] = np.vstack([previous, x]), url
        times[s] = [started, received]
    return times


def batch(fw, symbols, week, cut, monday, clip=False):
    assert week["start"] < cut < week["expires"]
    item = {
        "start": week["start"],
        "week": week["week"],
        "monday": monday,
        "missing": [],
        "expires": week["expires"],
        "cutoff": cut,
    }
    targets = [("feed_sha", cut)]
    if clip:
        item["prefix_check"] = cut - o.QUARTER
        targets.append(("clip_sha", cut - o.QUARTER))
    for attr, clock in targets:
        raw, expiry, n = h.signal.radar.payload(fw, symbols, item, clock)
        assert expiry == week["expires"] and n == len(symbols)
        if monday:
            raw = h.earlier.mon.strip_prices(raw)
        item[attr] = hashlib.sha256(raw).hexdigest()
    return item


def first_only(packets, cut):
    """Older reviews and the second sighting of an event cannot be credited."""
    seen = set()
    current = []
    repeats = 0
    for block in packets:
        for row in block["rows"]:
            assert row["t"] <= cut
            identity = row["event"]
            if identity in seen:
                repeats += 1
                continue
            seen.add(identity)
            if row["t"] == cut:
                current.append(row)
    return current, len(seen) - len(current), repeats


def causal_features(entry, bars):
    """Use the last two closed H4 periods plus only the elapsed M5 prefix at t."""
    t = entry["t"]
    width = 4 * m.rule.HOUR
    a = (t // width - 2) * width
    i, j = bars[:, 0].searchsorted([a, t])
    return m.rule.features(entry, bars[i:j])


def observe(exe, desk, book, symbols, week, cut, minimum):
    fw = r.memory(desk, book)
    mon = cut <= week["end"]
    packets = []
    if not mon:
        prev = batch(fw, symbols, week, week["end"], True)
        packets.append(h.signal.collect(exe, fw, symbols, prev))
    begin = week["start"] if mon else week["end"]
    target = batch(fw, symbols, week, cut, mon, cut - begin > o.QUARTER)
    last = h.signal.collect(exe, fw, symbols, target)
    packets.append(last)
    current, old, repeats = first_only(packets, cut)
    found = []
    for row in current:
        entry = dict(row, expires=week["expires"])
        reason = h.signal.radar.reason(entry, minimum)
        item = {"review": entry, "reason": reason, "passes": False}
        if not reason:
            v = causal_features(entry, book[entry["symbol"], "5m"][0])
            room = r.accepts(entry)
            rejected = bool(m.rule.condition(*v, m.rule.RULES.index("m15_edge_reject")))
            item.update(
                room=room,
                edge_rejection=rejected,
                features=v,
                passes=bool(room and rejected),
            )
        found.append(item)
    return {
        "new": found,
        "earlier_excluded": old,
        "duplicate_excluded": repeats,
        "prefixes": [v["feed_sha"] for v in packets],
        "truncated": target.get("clip_sha"),
        "prior_prefix_count": last.get("clipped"),
        "decisions": sum(v["decisions"] for v in packets),
    }


def run():
    cfg, cut = config()
    start = now()
    if SIGNAL.exists() or (ROOT / "receipt.json").exists() or start >= cut:
        raise ValueError("Cannot replay or replace a first sighting")
    build, desk, paper = o.load_adapter()
    _, reference = r.config()
    native = reference["native"]
    code = subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip()
    client = audit.base.History()
    symbols = cfg["symbols"]
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(6) as pool:
        future = pool.submit(warm, client, pool, symbols, desk, cut)
        folder = Path(tmp)
        bridge = folder / "main.swift"
        bridge.write_text(h.signal.source())
        assert o.sha(bridge) == native["bridge"]
        exe = h.signal.radar.compile_native(
            build, folder, depth=True, bridge=bridge, transform=h.signal.mirror
        )
        assert o.sha(folder / "Source.swift") == native["generated"]
        book, week, until = future.result()
        print("Prepared", len(book), "closed series", until, flush=True)
        if until < cut - o.FIVE:
            wait_until(cut - o.FIVE + 1200)
            append(book, pool, client, symbols, until, cut - o.FIVE)
        if now() >= cut:
            raise ValueError("Late pre-close snapshot")
        previous = observe(
            exe, desk, book, symbols, week, cut - o.QUARTER, paper.MIN_STOP_FRACTION
        )
        ready = now()
        assert ready < cut
        print("Waiting for preregistered close", cut, flush=True)
        wait_until(cut + 1200)
        times = append(book, pool, client, symbols, cut - o.FIVE, cut)
        seen = observe(exe, desk, book, symbols, week, cut, paper.MIN_STOP_FRACTION)
        assert previous["prefixes"][-1] == seen["truncated"]
        captured = now()
        for t0, t1 in times.values():
            validate_clock(cut, t0, t1, captured, cut + paper.FRESH_MS)
        seen.update(
            prepared=ready,
            started=start,
            observed=captured,
            requested_close=cut,
            reads=times,
            week=week["week"],
            native=native,
            code=code,
            prior_prefix=previous["prefixes"][-1],
            type="research_observation",
            training_eligible=False,
            production_eligible=False,
        )
        write_once(SIGNAL, seen)
        committed = now()
        assert captured <= committed < cut + o.FIVE
        print("Observation committed", committed, "new", len(seen["new"]), flush=True)
        quotes = []
        for item in seen["new"]:
            if not item["passes"]:
                continue
            row = item["review"]
            wait_until(cut + o.FIVE + 1200)
            sym, x, first, last = closed_update(
                client, row["symbol"], cut, cut + o.FIVE
            )
            price = float(x[0, 4])
            validate_clock(cut + o.FIVE, first, last, now(), cut + paper.FRESH_MS)
            quotes.append(
                {
                    "symbol": sym,
                    "event": row["event"],
                    "received": last,
                    "started": first,
                    "price": price,
                    "levels": h.signal.radar.levels(
                        row, price, paper.MIN_STOP_FRACTION
                    ),
                }
            )
    receipt = {
        "code": code,
        "source": o.sha(Path(__file__)),
        "started": start,
        "close": cut,
        "recorded": committed,
        "finished": now(),
        "next_closed_quotes": quotes,
        "markets": len(times),
        "qualified": sum(v["passes"] for v in seen["new"]),
        "files": {
            p.name: o.sha(p)
            for p in (
                ROOT / "config.json",
                ROOT / "failed-cut.json",
                ROOT / "next-cut.json",
                SIGNAL,
            )
        },
        "orders": 0,
        "forward_adjudications": 0,
        "training_eligible": False,
        "production_eligible": False,
    }
    write_once(ROOT / "receipt.json", receipt)


if __name__ == "__main__":
    run()

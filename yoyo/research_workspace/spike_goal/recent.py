"""Rehydrate the locked Mac signal clocks for the rolling six months ending Dec 18 UTC.

.venv/bin/python -m yoyo.research_workspace.spike_goal.recent <directory>
Use the same closed prefixes and realized funding source. December is a historical
extension, not an independent trial. Freeze the both-side M4-leaders rule before reading.
"""
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import capacity
from . import capital as c
from . import depth
from . import expanded as e
from . import funding as f
from . import leaders as l
from . import observe as o
from . import peers as p
from . import quarter as q
from . import quarter_capital as qc
from . import radar
from . import resonance as r

START, SPLIT, END = map(o.millis, ("2026-06-18", "2026-12-01", "2026-12-18"))
WINDOWS = {"recent": (START, END)}
RANK_SOURCE = p.ROOT / "exp-spike-m4-leaders-okx26-20261219-v1" / "okx26-leaders.json.gz"
RANKS = "56ce610598b14b49f325f89815ed8443f0a5b0b290b09e81a63f3eaa3375efe8"
ARM = "V4.2-both"


def history(symbol, previous, fetch):
    """Copy the earlier funding ticks exactly and verify the overlap on the first day."""
    rates = {t:v for t,v in previous["ticks"] if START <= t <= SPLIT}
    assert min(rates) == START and max(rates) == SPLIT
    cursor = END+1
    sources = {}
    for _ in range(6):
        url = ("https://www.okx.com/api/v5/public/funding-rate-history"
               f"?instId={symbol}&after={cursor}&limit=100")
        payload = fetch(url)
        sources[url] = hashlib.sha256(payload).hexdigest()
        response = json.loads(payload)
        if response.get("code") != "0" or not response["data"]:
            raise ValueError(f"No realized rates for {symbol}")
        oldest = min(int(x["fundingTime"]) for x in response["data"])
        assert oldest < cursor
        for x in response["data"]:
            t = int(x["fundingTime"])
            assert x["instId"] == symbol and t < cursor
            if SPLIT <= t <= END:
                f.merge(rates, t, float(x["realizedRate"]))
        if oldest <= SPLIT:
            break
        cursor = oldest
    else:
        raise ValueError("Unable to reach funding overlap")
    times = sorted(rates)
    assert times[-1] == END and max(b-a for a,b in zip(times,times[1:])) <= f.EIGHT
    return dict(ticks=[[t,rates[t]] for t in times], sources=sources)


def schedule(fw, original):
    jobs = []
    for w, cut in o.weeks(fw.week_window, START, END):
        names = capacity.available(original["first"], w["start"])
        assert tuple(original["symbols"]) == names
        check = w["start"] + 3*p.DAY + 7*o.QUARTER
        jobs.append(dict(week=w["week"], period="recent", start=w["start"], cutoff=cut,
                         prefix_check=check if w["start"] >= SPLIT-p.DAY and check < cut else None, missing=[]))
    return jobs


def review(feed, original, selected, fw, minimum):
    old = {b["week"]: b for b in original["batches"] if b["period"] == "primary"}
    for b in feed["batches"]:
        if b["week"] in old:
            assert b["feed_sha"] == old[b["week"]]["feed_sha"]
        b["rows"] = q.merge(b.pop("expanded"), b.pop("early"))
    radar.decisions(feed["batches"], fw, minimum, WINDOWS)
    current = depth.index(feed["batches"], "recent")
    shared = {k:v for k,v in depth.index(original["batches"], "primary").items() if v["t"] >= START}
    assert {k:v for k,v in current.items() if v["t"] < SPLIT} == shared
    grid = np.arange(START-288*o.FIVE, END+o.FIVE, o.FIVE)
    prices, hashes = {}, {}
    for s in feed["symbols"][1:]:
        frame, digest = c.bars(s, START, END)
        assert np.array_equal(frame.index.as_unit("ms").asi8, grid)
        prices[s] = frame.close.values
        hashes[s] = digest
    ranks, events = {}, []
    for key, t in current.items():
        if t["arm"] != ARM or "levels" not in t:
            continue
        if t["model"] == "M4-A":
            i = int(grid.searchsorted(t["t"]))
            assert grid[i] == t["t"] == t["msb"] and t["close"] == prices[t["symbol"]][i]
            ranks[key] = dict(l.rank(feed["symbols"][1:], t["symbol"], prices, i), t=t["t"], week=t["week"])
            if t["t"] < SPLIT:
                assert ranks[key] == selected[key]
            if ranks[key]["rank"] > 2:
                continue
        events.append(key)
    return dict(ranks=ranks, selected=events, hashes=hashes, shared=len(shared))


def main(root):
    out = root / "okx26-recent.json.gz"
    if out.exists():
        raise FileExistsError(out)
    original = p.archive(l.BASE / "okx26-quarter.json.gz", qc.FEED)
    earlier = p.archive(RANK_SOURCE, RANKS)
    _, fw, paper = o.load_adapter()
    jobs = schedule(fw, original)
    old = {**c.read(p.BASE, "funding")["data"],
           **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        feed = radar.run(compare=True, traps=True, depth=True, quarters=True, schedule=jobs, windows=WINDOWS)
        check = review(feed, original, earlier["periods"]["primary"]["events"], fw, paper.MIN_STOP_FRACTION)
        used = sorted({t["symbol"] for b in feed["batches"] for t in b["rows"] if t["event"] in check["selected"]})
        fees = dict(zip(used, pool.map(lambda s: history(s, old[s], f.get), used)))
    feed.update(inputs=[qc.FEED, RANKS, c.FILES["funding"], e.FUNDING_HASH], funding=fees, **check)
    print("Shared decisions, selected, symbols", check["shared"], len(check["selected"]), len(used))
    payload = c.pack(feed)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

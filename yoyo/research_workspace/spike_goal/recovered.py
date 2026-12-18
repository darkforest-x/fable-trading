"""Compare adding a native V3 M2-A after V4.2 single sweep recovery to the locked leaders.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.recovered <directory>
Only closed hourly bars and the latest already visible chart levels enter the gate.
The ETH discovery trace is excluded from the historical policy and every account.
"""
import hashlib
import platform
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from . import capital as c
from . import depth_capital as dc
from . import expanded as e
from . import leaders as l
from . import observe as o
from . import peers as p
from . import quarter_capital as qc
from . import radar_capital as cap
from . import recent as u
from . import recent_capital as uc
from . import resonance as r


def gate(h, boxes, t):
    """At confirmed M2-A close t, use only H1 low/close and chart ready/low/line through t."""
    assert t % (r.HOUR*1000) == 0
    at = t//1000
    levels = [{k:b[k] for k in ("ready","low","line")} for b in boxes if b["ready"] <= at]
    observed = h[h[:,0]+r.HOUR <= at]
    assert len(observed) and observed[-1,0]+r.HOUR == at
    state = r.decide(observed, levels, at)
    assert state == r.decide(h, boxes, at)
    if state["state"] == "recovered":
        assert state["ready"] < state["sweep"] <= state["reclaim"] <= at
    return dict(state, decision=t)


def discovery(h, boxes, feed):
    """Describe the user's example only. Touch marks are five-minute close timestamps in ms."""
    symbol = "ETH-USDT-SWAP"
    t = o.millis("2026-12-17")+6*r.HOUR*1000
    rows = [a for b in feed["batches"] for a in b["rows"] if a["symbol"] == symbol and a["t"] == t
            and a["model"] == "M2-A" and a["arm"] == "V3" and "levels" in a]
    row, = rows
    result = gate(h, boxes, t)
    box, = [b for b in boxes if b["ready"] == result["ready"]]
    price, digest = c.bars(symbol, u.START, u.END)
    assert digest == feed["hashes"][symbol]
    stamps = price.index.as_unit("ms").asi8
    swept = (stamps > box["ready"]*1000) & (stamps <= t) & (price.low.values < box["line"])
    i = int(np.flatnonzero(swept)[0])
    assert (result["sweep"]-3600)*1000 < stamps[i] <= result["sweep"]*1000
    levels = {"v4_low": box["low"], "v4_mid": box["mid"], "v4_high": box["high"],
              "v3_mid": row["mid"], "monday_high": row["target"]}
    path = {}
    for name, level in levels.items():
        hits = np.flatnonzero((stamps > stamps[i]) & (price.high.values >= level))
        closes = np.flatnonzero((stamps > stamps[i]) & (price.close.values > level))
        path[name] = dict(level=level, touch=int(stamps[hits[0]]) if len(hits) else None,
                          close_above=int(stamps[closes[0]]) if len(closes) else None)
    same_day = [a["event"] for b in feed["batches"] for a in b["rows"]
                if a["symbol"] == symbol and a["event"] in feed["selected"]
                and t-14*r.HOUR*1000 <= a["t"] < t+10*r.HOUR*1000]
    return dict(symbol=symbol, event=row["event"], gate=result, quote=row["entry"], quote_t=row["entry_time"],
                low=float(price.low.iat[i]), first_under=int(stamps[i]), invalidated=box["end"], path=path,
                both_selected_local_day=same_day, sha256=digest)


def compare(name, prior, reference, decisions, fees):
    market, grid = dc.market_for(name, prior["instruments"], fees)
    base = l.select([t for t in prior["tickets"] if t["event"].startswith(u.ARM+"/")],
                    reference["events"], "leaders")
    extra = [t for t in prior["tickets"] if t["event"].startswith("V3/") and t["model"] == "M2-A"]
    assert {t["event"] for t in extra if not t["draw"]} == set(decisions)
    assert all(t["side"] == 1 and t["time"] == decisions[t["event"]]["decision"]+o.FIVE
               for t in extra if not t["draw"])
    added = [t for t in extra if decisions[t["event"]]["state"] == "recovered"]
    selected = {t["event"] for t in added}
    alt = {cap.key(t):t for t in prior["alternative"]}
    before = cap.evaluate(base, alt, market, grid)
    after = cap.evaluate(base+added, alt, market, grid)
    deltas = {}
    for key, previous in reference["accounts"][u.ARM]["leaders"].items():
        a, b = before[key], after[key]
        assert all(a[k] == v for k, v in previous.items() if k not in ("funded_m4","m4_net"))
        taken = [x for x in b["accepted"] if x["event"] in selected]
        prior_ids = {x["event"] for x in a["accepted"]}
        current_ids = {x["event"] for x in b["accepted"]}
        deltas[key] = dict(added=len(taken), net=sum(x["net"] for x in taken),
                           displaced=sorted(prior_ids-current_ids), indirect=sorted(current_ids-prior_ids-selected),
                           delta=b["end"]-a["end"])
    success = (after["all"]["end"] > before["all"]["end"] and
               after["matched"]["end"] > max(after[key]["end"] for key in ("random1","random2")))
    print(name, Counter(t["state"] for t in decisions.values()), "selected",len(selected),
          "change", deltas["all"], "balances",[round(a["end"],4) for a in after.values()],
          "drawdown", after["all"]["max_dd"], flush=True)
    return dict(decisions=decisions, selected=sorted(selected), base=before, combined=after, change=deltas,
                improvement=success)


def main(root):
    import nautilus_trader
    out = root / "okx26-recovered.json.gz"
    if out.exists():
        raise FileExistsError(out)
    ledger = p.archive(l.BASE / "okx26-quarter-capital.json.gz", l.LEDGER)
    feed = p.archive(l.BASE / "okx26-quarter.json.gz", qc.FEED)
    reference = p.archive(u.RANK_SOURCE, u.RANKS)
    modes = p.archive(r.MODES, r.INPUTS["boxes"])
    recent = p.archive(p.ROOT/"exp-spike-quarter-recent-okx26-20261219-v1"/"okx26-recent.json.gz", uc.FEED)
    fees = {**c.read(p.BASE,"funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    versions = [platform.python_version(), np.__version__, pd.__version__, nautilus_trader.__version__]
    assert versions == reference["versions"] == ledger["engine"]["versions"]
    assert ledger["risk"] == [c.CAPITAL, c.SLOTS, c.RISK, c.CAP] and ledger["costs"] == [c.MAKER,c.TAKER,c.SLIP]
    assert modes["window"] == 24 and tuple(o.PERIODS["primary"])[1] == u.SPLIT
    result = dict(versions=versions, costs=ledger["costs"], risk=ledger["risk"], windows=o.PERIODS,
                  inputs=[l.LEDGER,qc.FEED,u.RANKS,r.INPUTS["boxes"],uc.FEED,c.FILES["funding"],e.FUNDING_HASH])
    decisions = {name:{} for name in o.PERIODS}
    for symbol in feed["symbols"][1:]:
        base = symbol.split("-")[0]
        source = modes["periods"]["1H"]["symbols"][base]
        h = r.hourly(base)
        assert hashlib.sha256(h.tobytes()).hexdigest() == source["data_sha256"]
        boxes = source["single"]
        assert all(a["ready"] < b["ready"] for a,b in zip(boxes, boxes[1:]))
        if base == "ETH":
            result["discovery"] = discovery(h, boxes, recent)
        for b in feed["batches"]:
            for t in b["rows"]:
                if (t["arm"],t["model"],t["symbol"]) != ("V3","M2-A",symbol) or "levels" not in t:
                    continue
                assert t["t"] == t["msb"] and t["side"] == 1 and t["t"] < u.SPLIT
                assert t["event"] not in decisions[b["period"]]
                decisions[b["period"]][t["event"]] = gate(h, boxes, t["t"])
    result["periods"] = {name:compare(name, ledger["periods"][name], reference["periods"][name], d, fees)
                         for name,d in decisions.items()}
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

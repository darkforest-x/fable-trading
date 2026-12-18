"""One post-hoc M1-C gate on previously observed OKX26 history, with frozen native fills.

.venv/bin/python -m yoyo.research_workspace.spike_goal.resonance <directory>
Only the latest visible native 1H box and closed 1H lows/closes enter the decision.
"""
import hashlib
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ..playbook_recovery.lower_breaks import hourly
from . import capital as c
from . import expanded as e
from . import observe as obs
from . import peers as p
from . import touch

LEDGER = p.ROOT / "exp-spike-m1m4-okx26-capital-20261219-v1"
MODES = obs.ROOT / "experiments/active/exp-playbook-v42-modes-okx26-20261218-v1/okx26-modes.json.gz"
INPUTS = dict(ledger="e5e836d0a7135ff2526580b12997d1787eeccf2063a2c902d91fbca6d1a026b5",
              boxes="7002c47c6e6ec3265507571bf120b0af1da256683b6b0a177073697b97ea6eb3",
              funding=e.FUNDING_HASH, **p.INPUTS)
HOUR = 3600


def decide(data, boxes, at):
    """First strict sweep and return through latest closed 1H bar. All timestamps in seconds."""
    latest = max((b for b in boxes if b["ready"] <= at), key=lambda b: b["ready"], default=None)
    if latest is None:
        return dict(state="unavailable")
    fields = {k:latest[k] for k in ("ready","low","line")}
    if latest["line"] <= 0:
        return dict(fields, state="invalid_line")
    closed = data[(data[:,0] >= fields["ready"]) & (data[:,0] + HOUR <= at)]
    assert len(closed) == (at-fields["ready"]) // HOUR
    first = np.flatnonzero(closed[:,3] < fields["line"])
    if not len(first):
        return dict(fields, state="no_sweep")
    j = int(first[0])
    fields["sweep"] = int(closed[j,0]) + HOUR
    back = np.flatnonzero(closed[j:j+25,4] >= fields["low"])
    if not len(back):
        return dict(fields, state="no_recovery")
    return dict(fields, state="recovered", reclaim=int(closed[j+back[0],0])+HOUR)


def classify(reviews, modes):
    out = {}
    for name in obs.PERIODS:
        rows = [r for b in reviews["batches"] if b["period"] == name for r in b["rows"]]
        out[name] = {r["event"]:dict(symbol=r["symbol"], at=r["t"]//1000)
                     for r in c.first_events(rows) if r["model"] == "M1-C"}
    assert modes["window"] == 24
    for base, record in modes["periods"]["1H"]["symbols"].items():
        if base == "BTC":
            continue
        h = hourly(base)
        if hashlib.sha256(h.tobytes()).hexdigest() != record["data_sha256"]:
            raise ValueError(f"Changed hourly history: {base}")
        boxes = [{k:b[k] for k in ("ready","low","line")} for b in record["single"]]
        for events in out.values():
            for event in events.values():
                if event["symbol"] != base + "-USDT-SWAP":
                    continue
                t = event["at"]
                state = decide(h, boxes, t)
                assert state == decide(h[h[:,0]+HOUR<=t], [b for b in boxes if b["ready"]<=t], t)
                event.update(state)
    return out


def accounts(tickets, market, times):
    groups = {"all":[t for t in tickets if not t["draw"]]}
    for draw, label in enumerate(("matched","random1","random2")):
        groups[label] = [t for t in tickets if t["matches"] == 2 and t["draw"] == draw]
    for label in ("random1","random2"):
        assert {t["event"] for t in groups[label]} == {t["event"] for t in groups["matched"]}
    result = {}
    for label, group in groups.items():
        a = c.allocate(group, market, times)
        admitted = {u["event"] for u in a["accepted"]}
        a["ambiguous"] = [t["event"] for t in group if t["event"] in admitted and
                          any(l["ambiguous"] for l in t["legs"])]
        result[label] = a
    return result


def period(name, previous, gates, fees):
    start, end = obs.PERIODS[name]
    times = np.arange(start - 288 * obs.FIVE, end + obs.FIVE, obs.FIVE)
    market, checks = {}, []
    for symbol, book in previous["instruments"].items():
        if not book["legs"]:
            continue
        frame, digest = c.bars(symbol, book["start"], end)
        assert digest == book["ohlc_sha256"]
        for ticket in previous["tickets"]:
            if ticket["symbol"] == symbol and any(l["ambiguous"] for l in ticket["legs"]):
                assert book["start"] == start
                checks.append(touch.check(ticket, frame.iloc[ticket["last"]].tolist()))
        offset = (book["start"] - start) // obs.FIVE
        rates = e.rates_for(fees[symbol]["ticks"], times[offset:])
        market[symbol] = np.pad(frame.close.values, (offset,0), constant_values=np.nan), np.pad(rates,(offset,0))

    all_tickets = previous["tickets"]
    assert {t["event"] for t in all_tickets if t["model"] == "M1-C"} == set(gates)
    for t in all_tickets:
        if t["event"] in gates and not t["draw"]:
            assert gates[t["event"]]["at"] * 1000 + obs.FIVE == t["time"]
    keep = {key for key, v in gates.items() if v["state"] == "recovered"}
    gated = [t for t in all_tickets if t["event"] not in gates or t["event"] in keep]
    omitted = [t for t in all_tickets if t["event"] not in gates]
    new = accounts(gated, market, times)
    null = accounts(omitted, market, times)
    resolved = {a["event"] for a in checks if not a["protection_before_second"]}
    assert all(set(a["ambiguous"]) <= resolved for group in (new, null) for a in group.values())
    original = previous["accounts"]
    for label, a in accounts(all_tickets, market, times).items():
        assert abs(a["end"]-original[label]["end"]) < 1e-7
        assert abs(a["max_dd"]-original[label]["max_dd"]) < 1e-10
        assert a["skips"] == original[label]["skips"]
    passes = (new["all"]["end"] > max(original["all"]["end"], null["all"]["end"]) and
              new["matched"]["end"] > max(new[k]["end"] for k in ("random1","random2")))
    return dict(gates=gates, checks=checks, counts=dict(Counter(x["state"] for x in gates.values())),
                kept=len(keep), new=new, omit=null, passes=passes)


def main(path):
    out = path / "okx26-resonance.json.gz"
    if out.exists():
        raise FileExistsError(out)
    old = p.archive(LEDGER/"okx26-capital.json.gz", INPUTS["ledger"])
    fees = {**c.read(p.BASE,"funding")["data"],
            **p.archive(LEDGER/"okx26-funding.json.gz", INPUTS["funding"])["added"]}
    gates = classify(p.archive(p.REVIEWS, INPUTS["reviews"]), p.archive(MODES, INPUTS["boxes"]))
    result = dict(created=datetime.now(timezone.utc).isoformat(), inputs=INPUTS, periods={})
    for name in obs.PERIODS:
        r = period(name,old["periods"][name],gates[name],fees)
        result["periods"][name] = r
        print(name, r["counts"], r["passes"])
        for label in ("new","omit"):
            print(label, {k:(v["trades"],v["end"],v["max_dd"]) for k,v in r[label].items()})
    payload = c.pack(result)
    with out.open("xb") as f:
        f.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

"""Bound all subsets of the frozen native fills. No actionable hindsight rule.

At its admission j a ticket can use at most the same quantity per dollar as
when alone. Its signed contribution per entry dollar at any later marked time
is the standalone account's relative change g_j(t) times a fraction in [0,1].
Inductively, pre-entry equity is at most

    U_i = initial + sum_{j<i} U_j * max(0, g_j(t_i)).

Apply the same inequality at terminal settlement. Dropping a later loss even
after retaining an earlier unrealized gain is deliberate. The upper number
need not correspond to any coherent subset, let alone a tradable strategy.
Run ~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.bound <directory>
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import capital as c
from . import expanded as e
from . import observe as obs
from . import peers as p
from . import resonance as r


def envelope(tickets, market, times):
    ordered = sorted(tickets, key=lambda t: (t["i"], -t["score"], t["event"]))
    ticks = np.array([t["i"] for t in ordered] + [len(times)-1], dtype=int)
    ceiling = np.full(len(ticks), c.CAPITAL)
    assert np.all(np.diff(ticks) >= 0)
    rows = []
    for i, ticket in enumerate(ordered):
        future = ticks[i+1:]
        single = c.allocate([ticket], market, times, sample_at=future)
        assert single["trades"] == 1
        units = c.CAPITAL * min(c.RISK/ticket["risk"], c.CAP/ticket["price"])
        assert abs(single["accepted"][0]["units"]/units - 1) < 1e-10
        growth = single["sampled_equity"] / c.CAPITAL - 1
        assert np.isfinite(growth).all()
        assert abs(growth[-1] - ticket["net_r"] * units * ticket["risk"] / c.CAPITAL) < 1e-11
        # Round outward even for simultaneous admissions and tiny negative marks.
        ceiling[i+1:] += ceiling[i] * (np.maximum(0., growth) + 1e-12)
        rows.append(dict(event=ticket["event"], entry_cap=ceiling[i], end_fraction=growth[-1],
                         peak_positive_fraction=max(0.,float(growth.max()))))
    return dict(upper_usdt=float(ceiling[-1]), count=len(rows), rows=rows)


def check_period(name, previous, funding):
    start, end = obs.PERIODS[name]
    times = np.arange(start-288*obs.FIVE, end+obs.FIVE, obs.FIVE)
    market = {}
    for symbol, item in previous["instruments"].items():
        if not item["legs"]:
            continue
        frame, digest = c.bars(symbol, item["start"], end)
        assert digest == item["ohlc_sha256"]
        offset = (item["start"]-start) // obs.FIVE
        rates = e.rates_for(funding[symbol]["ticks"], times[offset:])
        market[symbol] = np.pad(frame.close.values, (offset,0), constant_values=np.nan), np.pad(rates,(offset,0))

    tickets = previous["tickets"]
    groups = {"all":[t for t in tickets if not t["draw"]]}
    for i, label in enumerate(("matched","random1","random2")):
        groups[label] = [t for t in tickets if t["draw"] == i and t["matches"] == 2]
    checked = {}
    for key, group in groups.items():
        old = previous["accounts"][key]
        actual = c.allocate(group, market, times)
        assert abs(actual["end"]-old["end"]) < 1e-7 and abs(actual["max_dd"]-old["max_dd"]) < 1e-10
        assert old["skips"] == actual["skips"] and old["accepted"] == actual["accepted"]
        bound = envelope(group, market, times)
        assert bound["upper_usdt"] >= actual["end"]
        checked[key] = dict(bound, actual=actual["end"])
    return checked


def main(path):
    out = path / "okx26-bound.json.gz"
    if out.exists():
        raise FileExistsError(out)
    history = p.archive(r.LEDGER/"okx26-capital.json.gz", r.INPUTS["ledger"])
    funding = {**c.read(p.BASE,"funding")["data"],
               **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    result = dict(created=datetime.now(timezone.utc).isoformat(), inputs=history["inputs"],
                  ledger=r.INPUTS["ledger"], initial=c.CAPITAL, periods={})
    for name in obs.PERIODS:
        checked = check_period(name,history["periods"][name],funding)
        result["periods"][name] = checked
        print(name, {k:(s["count"],s["actual"],s["upper_usdt"]) for k,s in checked.items()}, flush=True)
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

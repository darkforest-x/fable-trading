"""Measure the existing 24h M4-A leader condition on the closed-quarter M1 feed.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.leaders <directory>
At the original H1 confirmation t, rank non-BTC peers by close(t)/close(t-24h).
Only the cohort available at the weekly warmup is known to the original desk.
Do not rank on the execution quote or any future control clock.
"""
import platform
import sys
from pathlib import Path

import numpy as np

from . import capital as c
from . import confirmation_capital as cc
from . import depth_capital as dc
from . import expanded as e
from . import observe as o
from . import peers as p
from . import quarter_capital as q
from . import radar_capital as cap
from . import resonance as r

BASE = p.ROOT / "exp-spike-m1-quarter-okx26-20261219-v1"
LEDGER = "f268bd1249b2f7ce2a96833ac9b8fbd99c3cc526fd1ab93f303c069f47e801b4"
DAY = 86400000


def rank(peers, symbol, prices, i):
    """Both 5m indices mark an H1 close; stable ties retain desk order."""
    assert i >= 288 and symbol in peers and "BTC-USDT-SWAP" not in peers
    ratios = {s: float(prices[s][i] / prices[s][i-288]) for s in peers}
    assert len(ratios) == len(peers) and all(np.isfinite(x) and x > 0 for x in ratios.values())
    ranked = sorted(peers, key=ratios.get, reverse=True)
    return dict(symbol=symbol, rank=ranked.index(symbol)+1, leaders=ranked[:2], ratios=ratios)


def select(tickets, rows, policy):
    assert policy in ("all", "leaders", "omit")
    return [t for t in tickets if t["model"] != "M4-A" or policy == "all"
            or (policy == "leaders" and rows[t["event"]]["rank"] <= 2)]


def allocate(group, alt, market, grid):
    account = c.allocate(group, market, grid)
    stress = c.allocate(cap.downside(group, alt), market, grid)
    taken = {t["event"] for t in account["accepted"]}
    m4 = [t for t in account["accepted"] if t["model"] == "M4-A"]
    return dict(account, candidates=len(group), funded_m4=len(m4), m4_net=sum(t["net"] for t in m4),
                ambiguous=sum(cap.key(t) in alt and t["event"] in taken for t in group),
                stress={k: stress[k] for k in ("end", "max_dd", "trades")})


def period(name, feed, old, fees):
    market, grid = dc.market_for(name, old["instruments"], fees)
    prices = {s: pair[0] for s, pair in market.items()}
    times = {int(t):i for i,t in enumerate(grid)}
    extra, rows = {}, {}
    start, end = o.PERIODS[name]
    for b in feed["batches"]:
        if b["period"] != name:
            continue
        peers = [s for s in feed["symbols"][1:] if s not in b["missing"]]
        for x in b["rows"]:
            if "levels" not in x or x["model"] != "M4-A":
                continue
            s, t = x["symbol"], x["t"]
            assert x["msb"] == t and t % 3600000 == 0 and t+o.FIVE == x["entry_time"]
            for symbol in peers:
                if symbol not in prices:
                    left = max(start, p.ready(feed["first"][symbol]["5m"]))
                    frame, digest = c.bars(symbol, left, end)
                    offset = (left-start)//o.FIVE
                    assert np.array_equal(frame.index.as_unit("ms").asi8, grid[offset:])
                    prices[symbol] = np.pad(frame.close.values, (offset,0), constant_values=np.nan)
                    extra[symbol] = digest
            i = times[t]
            assert grid[i-288] == t-DAY and x["close"] == prices[s][i] and x["entry"] == prices[s][i+1]
            rows[x["event"]] = dict(rank(peers, s, prices, i), t=t, week=b["week"])
    assert set(rows) == {u["event"] for u in old["tickets"] if u["model"] == "M4-A" and not u["draw"]}
    alt = {cap.key(t):t for t in old["alternative"]}
    accounts = {}
    for arm, base in old["accounts"].items():
        chosen = [t for t in old["tickets"] if t["event"].startswith(arm+"/")]
        accounts[arm] = {}
        for policy in ("all", "leaders", "omit"):
            filtered = select(chosen, rows, policy)
            actual = {group: allocate(sub, alt, market, grid) for group, sub in cc.groups(filtered)}
            if policy == "all":
                for group, current in actual.items():
                    assert all(current[k] == v for k, v in base[group].items() if k != "subset_ceiling")
            accounts[arm][policy] = actual
            a = actual["all"]
            print(name, arm, policy, "eligible M4", len({t["event"] for t in filtered if t["model"] == "M4-A"}),
                  a["trades"], a["funded_m4"], round(a["m4_net"], 2), round(a["max_dd"]*100, 2),
                  [round(v["end"], 2) for v in actual.values()], flush=True)
    return dict(events=rows, extra_prices=extra, accounts=accounts)


def main(path):
    import nautilus_trader
    import pandas as pd
    out = path / "okx26-leaders.json.gz"
    if out.exists():
        raise FileExistsError(out)
    feed = p.archive(BASE / "okx26-quarter.json.gz", q.FEED)
    previous = p.archive(BASE / "okx26-quarter-capital.json.gz", LEDGER)
    versions = [platform.python_version(), np.__version__, pd.__version__, nautilus_trader.__version__]
    if versions != previous["engine"]["versions"]:
        raise ValueError("Use the original Nautilus environment for exact allocation parity")
    assert feed["symbols"][0] == "BTC-USDT-SWAP"
    assert previous["engine"]["inputs"][0] == q.FEED
    assert previous["risk"] == [c.CAPITAL,c.SLOTS,c.RISK,c.CAP]
    fees = {**c.read(p.BASE, "funding")["data"],
            **p.archive(r.LEDGER/"okx26-funding.json.gz", e.FUNDING_HASH)["added"]}
    result = dict(inputs=[q.FEED, LEDGER, c.FILES["funding"], e.FUNDING_HASH], versions=versions,
                  risk=previous["risk"], costs=previous["costs"],
                  periods={name:period(name, feed, previous["periods"][name], fees) for name in o.PERIODS})
    payload = c.pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))

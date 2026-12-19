"""Settle only incremental BTC H1 plans against the frozen Mac portfolio.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_btc_hour_capital <directory> <feed SHA>
"""
from pathlib import Path
import sys

from . import mac_btc_hour as signal
from . import mac_monday_hour_capital as cash
from . import observe as o


def validate(feed):
    assert feed["symbols"][0]==signal.BTC
    for b in feed["batches"]:
        for r in b["rows"]:
            assert r["symbol"]==signal.BTC and r["event"].startswith("BTCH1/")
            assert r["arm"] in signal.clocks(b,b["cutoff"])
            assert r["t"]%o.QUARTER==0 and b["start"]<r["t"]<=b["cutoff"]


if __name__=="__main__":
    slug = "mac-btc-hour"
    root = Path(sys.argv[1])
    state = cash.prepare(root,sys.argv[2],slug,signal,"BTCH1/")
    validate(state[2])
    state[0]["sources"][Path(__file__).name] = o.sha(Path(__file__))
    cash.settle(root,slug,state)

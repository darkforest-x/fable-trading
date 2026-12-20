"""Test contemporaneous agreement of native chart durations on independent quotes.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_chart_agreement <directory>
Only archived broad-book economic representatives are counted. A shifted
control inherits the source invitation, not a second vote or an extra plan.
"""
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys

from . import mac_higher_anchor as anchor
from . import mac_v6_upper_relay as shared

m, o = shared.m, shared.o
RULE = m.RULE.with_name("MacChartAgreement.swift")
PREFIX = "ChartAgreement/"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let batches = try JSONDecoder().decode([[MacChartAgreement]].self, from: data)
let flags = batches.map { MacChartAgreement.evaluate($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(flags))
""")
    exe = folder/"agreement"
    subprocess.run(["swiftc", "-O", RULE, bridge, "-o", exe], check=True)
    return exe


def project(tickets, grid, picks):
    """Read the original delayed quote, contractual expiry and its representative's clock."""
    output, terms = {}, set()
    for t in tickets:
        if t["draw"]:
            continue
        key, i = t["event"], t["i"]
        clock = anchor.minutes(key, picks)
        assert clock in (5, 15, 30, 60, 120, 240) and t["side"] in (-1, 1)
        assert i > 0 and key not in output and grid[i] == t["time"] == grid[i-1]+o.FIVE
        contract = m.chain.cc.contract(t)
        if contract in terms:
            raise ValueError("Duplicate economic quote in archived representative book")
        terms.add(contract)
        output[key] = dict(time=int(t["time"]), symbol=t["symbol"], side=t["side"], chart=clock)
    return output


def decide(quotes):
    """Use distinct durations at exactly this close for the same symbol and signed direction."""
    groups = defaultdict(set)
    for q in quotes.values():
        groups[q["time"], q["symbol"], q["side"]].add(q["chart"])
    evidence = {}
    for k, q in quotes.items():
        charts = sorted(groups[q["time"], q["symbol"], q["side"]])
        evidence[k] = dict(q, signal=q["time"]-o.FIVE, charts=charts, supplement=len(charts) >= 2)
    return evidence


def check(quotes, proof, exe):
    """Rebuild every close with all other timestamps absent. Cross-check Swift independently."""
    batches = defaultdict(dict)
    for k, q in quotes.items():
        batches[q["time"]][k] = q
    events, flags = [], []
    for time in sorted(batches):
        group = batches[time]
        assert decide(group) == {k: proof[k] for k in group}
        events.append(list(group.values()))
        flags.append([proof[k]["supplement"] for k in group])
    request = json.dumps(events, allow_nan=False, default=lambda x: x.item()).encode()
    assert json.loads(subprocess.check_output([exe], input=request)) == flags
    return len(events)


def observer(folder, result):
    early = m.p.archive(m.chain.HIST/"okx26-early-week-capital.json.gz", anchor.mid.EARLY)
    later = m.p.archive(m.chain.study.BASE, m.chain.study.PRIOR)
    assert all(result[k] == early[k] == later[k] for k in ("risk", "versions", "costs"))
    exe = build(folder)
    result["batches"] = {}

    def observe(name, tickets, grid):
        source = early if name in m.chain.early.history.WINDOWS else later
        quotes = project(tickets, grid, source["periods"][name]["picks"])
        proof = decide(quotes)
        result["batches"][name] = check(quotes, proof, exe)
        return proof

    return observe


if __name__ == "__main__":
    shared.generate(Path(sys.argv[1])/"okx26-mac-v6-chart-agreement.json.gz", PREFIX, observer,
                    [__file__, RULE, anchor.__file__, m.chain.cc.__file__],
                    [anchor.mid.EARLY, m.chain.study.PRIOR])

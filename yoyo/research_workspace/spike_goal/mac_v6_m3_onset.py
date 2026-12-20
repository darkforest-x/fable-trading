"""Invite original signed quotes only at a new aligned same-symbol M3 vote.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_m3_onset <directory>
The final two same-week closed M15 states precede the delayed price. M3 is
never a synthetic trade. The earlier opposite-to-neutral arm is inactive.
"""
from pathlib import Path
import subprocess
import sys

from . import mac_v6_upper_relay as shared

m, prior = shared.m, shared.prior
cloud = prior.cloud
SOURCE = m.p.ROOT/"exp-spike-mac-v6-m3-release-okx26-20261220-v1"/"okx26-mac-v6-m3-release.json.gz"
SHA = "26367076b895d23062e7cd044f9bc62d5803f20a1cb159194a5f6e4da5535409"
RULE = m.RULE.with_name("MacM3Onset.swift")
PREFIX = "M3Onset/"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let asks = try JSONDecoder().decode([MacM3Onset].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(asks.map { $0.invite }))
""")
    exe = folder/"onset"
    subprocess.run(["swiftc", "-O", RULE, bridge, "-o", exe], check=True)
    return exe


def onset(ready, signal, direction, states):
    """Read only closed cells of this symbol after NY Monday ended at ready."""
    count = max(0, (signal-ready)//prior.Q)
    if count > len(states) or direction not in (-1, 1):
        raise ValueError("Incomplete M15 coverage or unsigned quote")
    visible = states[:count]
    if any(v not in (".", "+", "-") for v in visible[-2:]):
        raise ValueError("Unknown M3 state")
    vote = visible[-1] if count else "."
    previous = visible[-2] if count >= 2 else None
    clock = ready+count*prior.Q if count else None
    invite = previous == "." and vote == ("+" if direction == 1 else "-")
    return dict(signal=signal, ready=ready, direction=direction, clock=clock,
                vote=vote, previous=previous, supplement=invite)


def project(name, tickets, grid, feed, reference):
    """Join by original signal, not a random clock's displaced entry or a funding outcome."""
    proof = {}
    for t in tickets:
        if t["draw"]:
            continue
        k, s, i = t["event"], t["symbol"], t["i"]
        assert k not in proof and i > 0 and grid[i] == t["time"] == grid[i-1]+m.o.FIVE
        signal = int(grid[i-1])
        week = cloud.pace.week_window(signal)
        ready = week["end"]
        states = ""
        if signal >= ready+prior.Q:
            packet = feed["packets"][feed["windows"][name][week["week"]]]
            assert packet["start"] == week["start"] and signal < packet["expires"]
            assert ready == packet["start"]+cloud.p.DAY
            states = packet["states"][s]
            assert ready+((signal-ready)//prior.Q)*prior.Q <= packet["cutoff"]
        q = onset(ready, signal, t["side"], states)
        count = max(0, (signal-ready)//prior.Q)
        assert q == onset(ready, signal, t["side"], states[:count])
        old = reference[k]
        assert old["symbol"] == s and all(q[field] == old[field] for field in q if field != "supplement")
        assert q["supplement"] == (old["keep"] and old["previous"] == ".")
        assert not (q["supplement"] and old["supplement"])
        proof[k] = dict(q, symbol=s)
    assert proof.keys() == reference.keys()
    return proof


def observer(folder, result):
    previous = m.p.archive(SOURCE, SHA)
    feed = m.p.archive(cloud.old.old.BASE/"okx26-peer-cloud.json.gz", cloud.old.old.VOTES)
    assert feed["native"]["engines"] == cloud.pace.radar.ENGINES
    assert all(result[k] == previous[k] for k in ("risk", "versions", "costs", "locked", "windows"))
    assert cloud.old.old.VOTES in previous["inputs"]
    exe = build(folder)

    def observe(name, tickets, grid):
        proof = project(name, tickets, grid, feed, previous["periods"][name]["evidence"])
        queries = [{k: v for k, v in row.items() if k not in ("symbol", "supplement")}
                   for row in proof.values()]
        assert cloud.old.invoke(exe, queries) == [r["supplement"] for r in proof.values()]
        return proof

    return observe


if __name__ == "__main__":
    shared.generate(Path(sys.argv[1])/"okx26-mac-v6-m3-onset.json.gz", PREFIX, observer,
                    [__file__, RULE, cloud.__file__, cloud.pace.__file__], [SHA, cloud.old.old.VOTES])

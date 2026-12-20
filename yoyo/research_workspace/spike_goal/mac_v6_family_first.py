"""Invite the first strictly later family in an original NY coin-side week.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_family_first <directory>
Use the registered original broad confirmation stream. Terms, calendar copies,
funding eligibility, allocations and outcomes cannot free a consumed invitation.
"""
from collections import Counter, defaultdict
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys

from . import mac_v6_stop_flip as core

m = core.m
RULE = m.RULE.with_name("MacFamilyFirst.swift")
PREFIX = "FamilyFirst/"
week_window = core.shared.cloud.pace.week_window


def build(folder):
    exe = folder/"family"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return exe


def batches(rows, origin):
    """Project native signal time, symbol, direction, family, score and ID only."""
    groups = defaultdict(list)
    seen = set()
    for row in rows:
        k, at, symbol = row["event"], row["signal"], row["symbol"]
        family, side, score = row["model"].split("-")[0], row["side"], row["score"]
        if (k in seen or not k or at < origin or side not in (-1, 1)
                or family not in {"M1", "M2", "M4"} or not isfinite(score)):
            raise ValueError("Invalid native confirmation")
        seen.add(k)
        start = week_window(at)["start"]
        scope = f"{start}/{symbol}/{side}"
        groups[at, scope, start, symbol, side].append(dict(key=k, family=family, score=score))
    return [dict(time=at, scope=scope, start=start, symbol=symbol, side=side,
                 ready=start >= origin, rows=sorted(group, key=lambda x: x["key"]))
            for (at, scope, start, symbol, side), group in sorted(groups.items())]


def inspect(stream):
    """The first batch is context. Spend one invitation even if the plan is later rejected."""
    proof, anchors, selected = {}, {}, {}
    last = (-1, "")
    for batch in stream:
        at, scope, rows = batch["time"], batch["scope"], batch["rows"]
        if (at, scope) <= last or not rows:
            raise ValueError("Expected a complete, strictly ordered batch")
        last = at, scope
        first = anchors.setdefault(scope, batch)
        families = {r["family"] for r in first["rows"]}
        candidates = [r for r in rows if r["family"] not in families]
        pick = None
        if batch["ready"] and scope not in selected and candidates:
            assert at > first["time"]
            pick = min(candidates, key=lambda r: (-r["score"], r["key"]))["key"]
            selected[scope] = pick
        for r in rows:
            k = r["key"]
            assert k not in proof
            reason = ("partial" if not batch["ready"] else "anchor" if at == first["time"]
                      else "repeat" if r["family"] in families else "invite" if k == pick
                      else "tie" if pick else "spent")
            proof[k] = dict(signal=at, symbol=batch["symbol"], side=batch["side"], scope=scope,
                            family=r["family"], score=r["score"], reason=reason, supplement=k == pick)
    return proof, {s: dict(at=b["time"], events=[r["key"] for r in b["rows"]], picked=selected.get(s))
                   for s, b in sorted(anchors.items())}


def verify(stream, exe):
    """Cross-check event winners with a separate per-scope minimum and clipped Swift runs."""
    proof, anchors = inspect(stream)
    candidates = defaultdict(list)
    for k, v in proof.items():
        candidates[v["scope"]].append((v["signal"], -v["score"], k, v["family"]))
    for scope, rows in candidates.items():
        at = min(rows)[0]
        first = {f for stamp, _, _, f in rows if stamp == at}
        others = [r for r in rows if r[0] > at and r[3] not in first]
        winner = min(others)[2] if others and proof[min(rows)[2]]["reason"] != "partial" else None
        assert anchors[scope]["picked"] == winner
        assert {k for _, _, k, _ in rows if proof[k]["supplement"]} == ({winner} if winner else set())
    for end in (len(stream)//2, len(stream)):
        prefix = stream[:end]
        keys = [r["key"] for b in prefix for r in b["rows"]]
        assert inspect(prefix)[0] == {k: proof[k] for k in keys}
        data = json.dumps(prefix, allow_nan=False).encode()
        actual = json.loads(subprocess.check_output([exe], input=data))
        assert actual == [k for k in keys if proof[k]["supplement"]]
    return proof, anchors


def observe(inputs, bars, exe):
    _, broad, _, grid, _, gates, _ = inputs
    original = {t["event"]: t for t in broad["tickets"] if not t["draw"]}
    assert original.keys() == gates.keys()
    events = []
    for k, t in original.items():
        at = int(grid[t["i"]-1])
        assert at == gates[k]["signal"] == t["time"]-m.o.FIVE
        events.append(dict(signal=at, **{v: t[v] for v in ("event", "symbol", "model", "score", "side")}))
    stream = batches(events, int(grid[288]))
    evidence, anchors = verify(stream, exe)
    assert evidence.keys() == gates.keys()
    # Validate after selection. Equal terms cannot create two distinct confirmations.
    contracts = defaultdict(list)
    for k, t in original.items():
        contracts[m.chain.cc.contract(t)].append(k)
    aliases = [sorted(group) for group in contracts.values() if len(group) > 1]
    for group in aliases:
        assert len({(evidence[k]["signal"], evidence[k]["scope"]) for k in group}) == 1
        assert sum(evidence[k]["supplement"] for k in group) <= 1
    return evidence, dict(batches=len(stream), scopes=anchors, aliases=sorted(aliases),
                          reasons=dict(Counter(v["reason"] for v in evidence.values())))


if __name__ == "__main__":
    core.generate(Path(sys.argv[1])/"okx26-mac-v6-family-first.json.gz", PREFIX, build, observe, [__file__, RULE])

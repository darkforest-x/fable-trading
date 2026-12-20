"""Supplement on confirmed first-target evidence from a strictly prior larger chart.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_anchor_paid <directory>
Only the original first leg can publish. No runner status, future outcome,
later funding, score re-ranking or search for an older winning anchor.
"""
from decimal import Decimal
import json
from math import ulp
from pathlib import Path
import subprocess
import sys

from . import mac_higher_anchor as higher
from . import mac_v6_upper_relay as shared

m, o, anchor = shared.m, shared.o, higher.anchor
RULE = m.RULE.with_name("MacPaidAnchor.swift")
PREFIX = "PaidAnchor/"
SOURCE = m.p.ROOT/"exp-spike-mac-higher-anchor-okx26-20261219-v1"/"okx26-mac-higher-anchor.json.gz"
SHA = "23fcd25350abcb87197d23a35d31a0015b04710f5284f78dee5583e59baab5ce"


def build(folder):
    bridge = folder/"main.swift"
    bridge.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacPaidAnchor.Message].self, from: data)
var observer = MacPaidAnchor()
let decisions = rows.compactMap { observer.observe($0) }
FileHandle.standardOutput.write(try JSONEncoder().encode(decisions))
""")
    exe = folder/"paid"
    subprocess.run(["swiftc", "-O", RULE, bridge, "-o", exe], check=True)
    return exe


def verify_limit(symbol, target, fill):
    """Compare native quote units after the BTC scale round trip. Retain both raw numbers."""
    tick = Decimal("1e-10") if symbol == "PEPE-USDT-SWAP" else Decimal("1e-7")
    posted, actual = Decimal(str(target)), Decimal(str(fill))
    if posted.quantize(tick) != posted or actual.quantize(tick) != posted:
        raise ValueError("Native TP1 is not on the same research tick as its target")
    if fill != target:
        return dict(target=target, fill=fill, tick=str(tick), ulps=abs(fill-target)/ulp(target))


def messages(tickets, leads, grid, differences=None):
    """Send queries at original confirmation and TP1 evidence at its native M5 close."""
    originals = {t["event"]: t for t in tickets if not t["draw"]}
    assert originals.keys() == leads.keys()
    updates = []
    for k, t in originals.items():
        lead = leads[k]
        signal, parent = int(grid[t["i"]-1]), lead["source"]
        assert signal == lead["signal"] == t["time"]-o.FIVE and t["side"] == lead["side"]
        active = False
        if parent:
            other = originals[parent]
            assert other["time"] < signal and other["symbol"] == t["symbol"]
            assert lead["chart"] < leads[parent]["chart"]
            assert lead["keep"] == (other["side"] == t["side"])
            active = signal < int(grid[other["end_i"]])
        else:
            assert not lead["keep"]
        updates.append(dict(event=k, time=signal, kind=0, symbol=t["symbol"], chart=lead["chart"],
                            side=t["side"], source=parent or None, aligned=lead["keep"], active=active))
        first, = [leg for leg in t["legs"] if leg["key"].endswith("/0")]
        close = int(grid[first["j"]])
        assert t["i"] < first["j"] <= t["end_i"] and t["time"] <= first["exit_time"] <= close
        if first["reason"] == 4:
            delta = verify_limit(t["symbol"], t["targets"][0], first["exit_price"])
            if delta is not None and differences is not None:
                differences[k] = delta
        updates.append(dict(event=k, time=close, kind=1, paid=first["reason"] == 4 and not first["ambiguous"]))
    return sorted(updates, key=lambda r: (r["time"], r["kind"], r["event"]))


def inspect(rows):
    """Read only receipt messages available strictly before each query, including time ties."""
    paid, evidence, last = {}, {}, (-1, -1)
    for row in rows:
        time, k = row["time"], row["event"]
        order = time, row["kind"]
        if order < last:
            raise ValueError("Receipt stream out of order")
        last = order
        if row["kind"] == 1:
            if row["paid"]:
                paid[k] = time
            continue
        assert k not in evidence and row["kind"] == 0
        at = paid.get(row["source"])
        assert at is None or at < time
        evidence[k] = dict(signal=time, symbol=row["symbol"], chart=row["chart"], side=row["side"],
                           source=row["source"], aligned=row["aligned"], active=row["active"], prior_target=at,
                           supplement=at is not None and row["aligned"] and row["active"])
    return evidence


def verify(rows, exe):
    """Verify time-ordered prefixes in Python and Swift against an independent strict join."""
    proof = inspect(rows)
    receipts = {r["event"]: r["time"] for r in rows if r["kind"] and r["paid"]}
    for q in proof.values():
        t = receipts.get(q["source"])
        assert q["prior_target"] == (t if t is not None and t < q["signal"] else None)
    for upto in (len(rows)//2, len(rows)):
        prefix = rows[:upto]
        stream = json.dumps(prefix, allow_nan=False).encode()
        chosen = [proof[r["event"]] for r in prefix if not r["kind"]]
        assert list(inspect(prefix).values()) == chosen
        assert json.loads(subprocess.check_output([exe], input=stream)) == [v["supplement"] for v in chosen]
    return proof


def observer(folder, result):
    reference = m.p.archive(SOURCE, SHA)
    early = m.p.archive(m.chain.HIST/"okx26-early-week-capital.json.gz", higher.mid.EARLY)
    later = m.p.archive(m.chain.study.BASE, m.chain.study.PRIOR)
    for src in (reference, early, later):
        assert all(result[k] == src[k] for k in ("risk", "versions", "costs"))
    for path in map(Path, (higher.__file__, anchor.__file__, anchor.RULE)):
        assert reference["sources"][path.name] == o.sha(path)
    selector, listener = anchor.build(folder), build(folder)
    result["raw_differences"] = {}

    def observe(name, tickets, grid):
        src = early if name in m.chain.early.history.WINDOWS else later
        leads = higher.observe(tickets, grid, src["periods"][name]["picks"], selector)
        assert leads == reference["periods"][name]["observed"]
        differences = result["raw_differences"][name] = {}
        return verify(messages(tickets, leads, grid, differences), listener)

    return observe


def overlap(result, a, b, keys):
    """Check all common signals. Only the first New York week can lack the same lead history."""
    start = result["windows"]["recent"][0]
    finish = anchor.day.pace.week_window(start)["expires"]
    partial = [k for k in keys if b[k]["signal"] < finish]
    different = sorted(k for k in partial if a[k] != b[k])
    for k in different:
        assert a[k]["source"] != b[k]["source"]
        assert all(a[k][f] == b[k][f] for f in ("signal", "symbol", "chart", "side"))
    result["partial"] = dict(until=finish, total=len(partial), changed=different,
                             decisions=[k for k in different if a[k]["supplement"] != b[k]["supplement"]])
    return [k for k in keys if b[k]["signal"] >= finish]


if __name__ == "__main__":
    shared.generate(Path(sys.argv[1])/"okx26-mac-v6-anchor-paid.json.gz", PREFIX, observer,
                    [__file__, RULE, higher.__file__, anchor.__file__, anchor.RULE],
                    [SHA, higher.mid.EARLY, m.chain.study.PRIOR], overlap_check=overlap)

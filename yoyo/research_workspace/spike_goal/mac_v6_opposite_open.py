"""Check standing Mac quotes for live opposite native plans on the same symbol.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_opposite_open <directory>
Consume publication and release notifications, never future exit times on entry.
Every broad quote participates regardless of its allocation or realized return.
"""
from collections import defaultdict
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from . import mac_v6_match_coverage as archive
from . import mac_v6_settled_return as past

m, h, warm, shared = past.m, past.h, past.warm, past.shared
RULE = m.RULE.with_name("MacOppositeOpen.swift")


def build(folder):
    exe = folder/"open"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return exe


def stream(pool, quotes):
    """Order by publication time, then final exits, then all new offers, then queries."""
    events = []
    for k, t in pool.items():
        s, time, _, side = t["contract"][:4]
        assert side in (-1, 1) and time == t["signal"]+m.o.FIVE < t["final"]
        assert t["final"] == max(leg[0] for leg in t["legs"])
        assert all(leg[1] <= leg[0] for leg in t["legs"])
        fields = dict(symbol=s, side=side, key=k)
        events.append(dict(fields, time=time, kind=1))
        events.append(dict(fields, time=t["final"], kind=0))
    for k, q in quotes.items():
        assert q["side"] in (-1, 1)
        events.append(dict(time=q["time"], kind=2, symbol=q["symbol"], side=q["side"], key=k))
    return sorted(events, key=lambda e: (e["time"], e["kind"], e["key"]))


def decide(events):
    live, proof, last = defaultdict(dict), {}, None
    for v in events:
        t, kind, k = v["time"], v["kind"], v["key"]
        stamp = t, kind, k
        if last is not None and stamp <= last:
            raise ValueError("Noncausal or duplicate notification")
        last = stamp
        s, side = v["symbol"], v["side"]
        active = live[s, side]
        if kind == 0:
            assert active.pop(k) < t
        elif kind == 1:
            assert k not in active
            active[k] = t
        else:
            assert kind == 2 and k not in proof and active
            other = live[s, -side]
            proof[k] = dict(time=t, symbol=s, side=side, keep=not other, opposite=sorted(other),
                            simultaneous=sorted(x for x, at in other.items() if at == t))
    return proof


def screen(pool, records, exe):
    events = stream(pool, records)
    decisions = decide(events)
    assert records.keys() == decisions.keys()
    # Cross-check the stream against separately reconstructed open intervals.
    by_coin = defaultdict(list)
    for k, r in pool.items():
        s, at, _, side = r["contract"][:4]
        by_coin[s, side].append((k, at, r["final"]))
    for k, v in decisions.items():
        actual = [(j, at) for j, at, end in by_coin[v["symbol"], -v["side"]] if at <= v["time"] < end]
        assert sorted(j for j, _ in actual) == v["opposite"]
        assert sorted(j for j, at in actual if at == v["time"]) == v["simultaneous"]
        assert v["keep"] == (not actual)
    for length in (len(events)//2, len(events)):
        prefix = events[:length]
        expected = {v["key"]: decisions[v["key"]] for v in prefix if v["kind"] == 2}
        assert decide(prefix) == expected
        blob = json.dumps(prefix, allow_nan=False).encode()
        assert json.loads(subprocess.check_output([exe], input=blob)) == [d["opposite"] for d in expected.values()]
    return decisions


def compare(a, b):
    shared = sorted(k for k in a.keys() & b.keys() if a[k]["time"] == b[k]["time"])
    return dict(shared=shared, different=[k for k in shared if a[k] != b[k]],
                changed=[k for k in shared if a[k]["keep"] != b[k]["keep"]])


def main(root):
    target = root/"okx26-mac-v6-opposite-open.json.gz"
    if target.exists():
        raise FileExistsError(target)
    identity = m.p.archive(archive.IDENTITY, archive.ID_SHA)
    old = m.p.archive(warm.SOURCE, warm.SHA)
    coverage = m.p.archive(warm.past.SOURCE, warm.past.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == old[k] == coverage[k] == identity[k] for k in ("risk", "costs", "versions"))
    assert old["windows"] == coverage["windows"] == identity["windows"]
    assert old["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(old["sources"])
    for f in map(Path, (__file__, RULE, past.__file__, archive.__file__, m.__file__, m.c.__file__, m.RULE,
                        m.src.__file__, h.__file__, shared.__file__, shared.week.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update({k: old[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=list(dict.fromkeys([*old["inputs"], warm.SHA, warm.past.SHA, archive.ID_SHA])),
                  sources=sources, selection={})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        exe = build(folder)
        for n in h.NAMES:
            if n == h.prior.NAME:
                _, (book, market, grid, _, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(n)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
            assert [grid[288], grid[-1]] == result["windows"][n]
            records = coverage["periods"][n]["records"]
            source = identity["periods"][n]
            pool = source["broad"]
            assert records.keys() == {k for k, r in source["calendar"].items() if r["ranked"]}
            for k, v in records.items():
                r = source["calendar"][k]
                assert (r["contract"][0], r["contract"][1], r["contract"][3], r["payer"]) == (
                    v["symbol"], v["time"], v["side"], v["payer"])
            proof = screen(pool, records, exe)
            info = past.pack(folder, n, book, market, grid, old["stress_bars"][n], records, proof)
            result["selection"][n] = dict(info, pool=len(pool))
            print(n, len(pool), len(records), info["kept"], info["eligible"], flush=True)
        result["overlap"] = compare(*(result["selection"][n]["proof"] for n in ("primary", "recent")))
        subprocess.run([m.src.VBT, "-m", shared.MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    assert result["runtime"] == old["runtime"]
    for n, period in result["periods"].items():
        for l, data in period.items():
            for key, value in data["accounts"].items():
                assert value["base"] == old["periods"][n][l]["accounts"][key]["base"]
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

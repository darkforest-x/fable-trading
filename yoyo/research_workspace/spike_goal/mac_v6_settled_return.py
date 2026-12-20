"""Observe the last fully settled interval before a native Mac confirmation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_settled_return <directory>
One unit of directional movement less the observed funding debit at its final
M5 close. This feature never estimates future funding or changes actual charges.
"""
from bisect import bisect_left
import gzip
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_prior_funding as funds
from . import mac_v6_warm_support as warm

m, h, shared = warm.m, warm.h, warm.shared
RULE = m.RULE.with_name("MacSettledReturn.swift")
MAX_GAP = 8*3600000


def build(folder):
    exe = folder/"settled"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return exe


def ticks(current, previous, start, end):
    """Use registered ticks, including genuine zeros. Verify the boundary before prepending."""
    result = [(t, r) for t, r in current if start <= t <= end]
    if previous:
        if not result or result[0][0] != start or tuple(previous[-1]) != result[0]:
            raise ValueError("Discontinuous settlement boundary")
        result.insert(0, tuple(previous[-2]))
    if not result or any(not isfinite(v) for _, v in result):
        raise ValueError("Missing settlement rate")
    if any(not 0 < b[0]-a[0] <= MAX_GAP for a, b in zip(result, result[1:])):
        raise ValueError("Inconsistent settlement spacing")
    return result


def message(at, side, history, times, prices):
    """All funding inputs and prices end strictly before signal close."""
    if side not in (1, -1) or len(history) < 2 or len(times) != len(prices) or times[-1] >= at:
        raise ValueError("Missing or unclosed observation")
    (a, ra), (b, rb) = history[-2:]
    if not (0 < b-a <= MAX_GAP and 0 < at-b <= MAX_GAP):
        raise ValueError("Invalid interval or same-close settlement")
    i, j = map(int, times.searchsorted([a, b]))
    if j >= len(times) or (times[i], times[j]) != (a, b):
        raise ValueError("Settlement close is absent")
    x, y = float(prices[i]), float(prices[j])
    if not (min(x, y) > 0 and all(isfinite(v) for v in (x, y, ra, rb))):
        raise ValueError("Invalid closed prices or rates")
    return dict(signal=at, side=side, start=a, settlement=b, first=x, last=y, initial=ra, rate=rb)


def decision(q):
    price = q["side"]*(q["last"]-q["first"])
    debit = q["side"]*q["last"]*q["rate"]
    return dict(q, move=price, debit=debit, keep=price > debit)


def screen(records, labels, market, grid, rates, previous, exe):
    """Read exactly two past ticks, independent of quote availability and realized orders."""
    begin, end = int(grid[288]), int(grid[-1])
    events = {}
    need = {labels[k]["symbol"] for k in records if labels[k]["settlement"] == begin}
    for symbol in sorted({r["symbol"] for r in records.values()}):
        prior = previous[symbol]["ticks"] if previous and symbol in need else []
        events[symbol] = ticks(rates[symbol]["ticks"], prior, begin, end)
    proof, requests = {}, []
    for k in sorted(records, key=lambda e: (labels[e]["signal"], e)):
        r, v = records[k], labels[k]
        s, at = v["symbol"], v["signal"]
        assert (s, at, v["side"], v["keep"]) == (r["symbol"], r["time"]-m.o.FIVE, r["side"], r["payer"])
        i = int(grid.searchsorted(at))
        assert i == r["i"]-1 and grid[i] == at
        count = bisect_left(events[s], (at,))
        q = message(at, v["side"], events[s][:count], grid[:i], market[s][0][:i])
        assert (q["settlement"], q["rate"]) == (v["settlement"], v["rate"])
        assert (q["rate"]*q["side"] > 0) == r["payer"]
        if q["start"] < begin:
            assert q["settlement"] == begin and previous
        for t, rate in events[s][count-2:count]:
            if t >= begin:
                assert rate == market[s][1][grid.searchsorted(t)]
        requests.append(q)
        proof[k] = dict(decision(q), symbol=s, payer=r["payer"], warm=q["start"] < begin)
    for length in (len(requests)//2, len(requests)):
        raw = json.dumps(requests[:length], allow_nan=False).encode()
        result = json.loads(subprocess.check_output([exe], input=raw))
        assert result == [v["keep"] for v in list(proof.values())[:length]]
    return proof


def pack(folder, name, book, market, grid, expected, records, proof):
    """Keep unmatched original offers; the paired clocks inherit source decisions only."""
    assert m.ranges((None, None, None, market, grid), folder, name) == expected
    assert records.keys() == proof.keys()
    enabled = {k for k, r in proof.items() if r["keep"]}
    paid = {k for k, r in records.items() if r["payer"]}
    missing = sorted(k for k in enabled if not records[k]["controls"])
    chosen = m.rule.source.pc.subset(book, set(records))
    groups = dict(m.chain.cc.groups(chosen["tickets"]))
    kept = {l: [t for t in group if t["event"] in enabled] for l, group in groups.items()}
    for g in (groups, kept):
        h.prior.early.paired(g)
        h.prior.early.paired({l: [t for t in ts if t["event"] in paid] for l, ts in g.items()})
    alt = {m.chain.cap.key(t): t for t in chosen["alternative"]}
    packed, arrays = {}, dict(grid=grid)
    for label, group in kept.items():
        assert {t["event"] for t in group} == (enabled if label == "all" else enabled-set(missing))
        assert all(x is y for x, y in zip(group, m.chain.cap.downside(group, alt), strict=True))
        rows, arrays[label] = m.src.pack_rows(group, paid, market, grid)
        legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                 release=[v["j"] for v in t["legs"]]) for t in group}
        packed[label] = dict(rows=rows, legs=legs, original=len(groups[label]), payers=len(paid & legs.keys()))
    (folder/f"{name}.gz").write_bytes(m.c.pack(packed))
    np.savez(folder/f"{name}.npz", **arrays)
    return dict(proof=proof, original=len(records), payers=len(paid), kept=len(enabled),
                eligible=len(paid & enabled), missing=missing)

def load_rates():
    base, _, _, fees, rolling = funds.chain.d.load()
    early = m.p.archive(funds.chain.early.EARLY/"okx26-early-rates.json.gz", funds.chain.early.RATES)["funding"]
    first = h.prior.early.rec.inputs()[0]["funding"]
    groups = dict(prior=first, winter=early, summer=early, preceding=fees, primary=fees, recent=rolling["funding"])
    return groups, [*base["inputs"], funds.chain.early.RATES, h.prior.early.rec.NATIVE.SHA]


def main(root):
    target = root/"okx26-mac-v6-settled-return.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(warm.SOURCE, warm.SHA)
    coverage = m.p.archive(warm.past.SOURCE, warm.past.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    base = m.frozen.extra.frozen
    original = m.p.archive(base.SOURCE, base.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == old[k] == coverage[k] == original[k] for k in ("risk", "costs", "versions"))
    assert old["windows"] == coverage["windows"] and tuple(old["keys"]) == shared.cover.KEYS
    assert old["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    rates, inputs = load_rates()
    sources = dict(old["sources"])
    for f in map(Path, (__file__, RULE, warm.__file__, m.__file__, m.c.__file__, m.RULE, m.src.__file__,
                        h.__file__, shared.__file__, shared.week.__file__, funds.__file__,
                        funds.chain.d.__file__, h.prior.early.rec.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update({k: old[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=list(dict.fromkeys([*old["inputs"], *inputs, warm.SHA, base.SHA, warm.past.SHA])),
                  sources=sources, selection={})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        exe = build(folder)
        for n in h.NAMES:
            if n == h.prior.NAME:
                _, (book, market, grid, ref, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(n)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
                ref = original["periods"][n]
            assert [grid[288], grid[-1]] == result["windows"][n]
            records = coverage["periods"][n]["records"]
            previous = rates["prior"] if n == "winter" else {}
            proof = screen(records, ref["proof"], market, grid, rates[n], previous, exe)
            info = pack(folder, n, book, market, grid, old["stress_bars"][n], records, proof)
            result["selection"][n] = info
            print(n, len(records), info["kept"], info["eligible"], flush=True)
        a, b = [result["selection"][n]["proof"] for n in ("primary", "recent")]
        shared_ids = sorted(k for k in a.keys() & b.keys() if a[k]["signal"] == b[k]["signal"])
        assert all(a[k] == b[k] for k in shared_ids)
        result["common"] = shared_ids
        subprocess.run([m.src.VBT, "-m", shared.MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    assert result["runtime"] == old["runtime"]
    for n, period in result["periods"].items():
        for label, data in period.items():
            for key, value in data["accounts"].items():
                assert value["base"] == old["periods"][n][label]["accounts"][key]["base"]
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

"""Test signed realized semivariance before each original Mac confirmation.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_semivariance <directory>
Reuse signed receipts and the original allocation adapter. Only the admission
mask changes. Four clocks are computed independently on each instrument.
"""
import gzip
from hashlib import sha256
import json
from math import fsum, isclose, log
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_breadth as source
from . import mac_v6_tiers as tiers
from .observe import FIVE

btc, m, h, loss = source.btc, source.m, source.h, source.loss
RULE = m.RULE.with_name("MacSemivariance.swift")


def inspect(times, prices, quote, side, payer):
    """Partition 288 signed log returns through the confirmation close, excluding the quote."""
    times, prices = np.asarray(times), np.asarray(prices, dtype="<f8")
    if (times.shape != (289,) or prices.shape != (289,) or
            isinstance(side, (bool, np.bool_)) or side not in (-1, 1) or not isinstance(payer, bool) or
            not np.isfinite(quote) or quote % FIVE or times[-1] + FIVE != quote or
            not np.all(np.diff(times) == FIVE) or not np.all(np.isfinite(prices) & (prices > 0))):
        raise ValueError("Invalid direction, role or incomplete own-symbol confirmation data")
    logs = list(map(log, prices))
    moves = [int(side)*(b-a) for a, b in zip(logs, logs[1:])]
    favorable = fsum(d*d for d in moves if d > 0)
    adverse = fsum(d*d for d in moves if d < 0)
    opposite = adverse > favorable
    return dict(start=int(times[0]), signal=int(times[-1]), quote=int(quote), side=int(side), payer=payer,
                favorable=favorable, adverse=adverse, opposite=opposite, drop=payer and opposite,
                digest=sha256(prices.tobytes()).hexdigest())


def observe(grid, prices, i, quote, side, payer):
    if i < 289 or i > len(grid) or i > len(prices):
        raise ValueError("Insufficient pre-quote closes")
    return inspect(grid[i-289:i], prices[i-289:i], quote, side, payer)


def verify(packets, proof, executable):
    raw = json.dumps(packets, allow_nan=False).encode()
    native = json.loads(subprocess.check_output([executable], input=raw))
    assert len(native) == len(proof) == len(packets)
    for check, item in zip(native, proof.values()):
        for field in ("adverse", "favorable"):
            assert isclose(check[field], item[field], rel_tol=1.e-10, abs_tol=1.e-17)
        assert check["drop"] == item["drop"] and check["opposite"] == item["opposite"]
    return dict(checked=len(native), drops=sum(v["drop"] for v in native),
                input_sha256=sha256(raw).hexdigest())


def prepare(folder, name, book, market, grid, records, ref):
    selection = btc.joint.prepare(folder, name, book, market, grid, records, ref["stress_bars"][name])
    assert selection == ref["selection"][name]
    with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as data:
        bars = dict(data)
    clocks, audits = {}, {}
    for label, group in m.chain.cc.groups(book["tickets"]):
        old = ref["periods"][name][label]["proof"]
        proof = clocks[label] = {}
        packets = []
        for t in group:
            k, i, symbol = t["event"], t["i"], t["symbol"]
            if k not in records:
                continue
            v = old[k]
            assert k not in proof and v["quote"] == grid[i] == t["time"]
            assert all(t[f] == v[f] for f in ("symbol", "side", "model", "i"))
            assert v["payer"] == records[k]["payer"]
            prices = market[symbol][0]
            args = i, t["time"], t["side"], v["payer"]
            obs = observe(grid, prices, *args)
            assert obs["signal"] == v["signal"]
            prefix = bars[symbol][:i, 2]
            assert observe(grid[:i], prefix, *args) == obs
            # Rewrite the quote and the next bar without copying the whole market.
            rewritten = np.r_[prefix[-289:], np.nan, -1.]
            assert observe(grid[i-289:i+2], rewritten, 289, *args[1:]) == obs
            packets.append(dict(prices=prefix[-289:].tolist(),
                                **{f: obs[f] for f in ("start", "signal", "quote", "side", "payer")}))
            # BTC endpoints are required by the replay adapter only, never used in this decision.
            proof[k] = dict(obs, i=i, symbol=symbol, model=t["model"], before=v["before"], at=v["at"])
        assert proof.keys() == old.keys()
        audits[label] = verify(packets, proof, folder/"check")
    assert clocks["all"].keys() == records.keys()
    assert all(v == clocks["all"][k] for k, v in clocks["matched"].items())
    assert clocks["matched"].keys() == clocks["random1"].keys() == clocks["random2"].keys()
    (folder/f"{name}-btc.gz").write_bytes(m.c.pack(clocks))
    return selection, audits


def overlap(left, right):
    shared = sorted(k for k in left.keys() & right.keys() if left[k]["signal"] == right[k]["signal"])
    fields = ("symbol", "model", "side", "quote", "start", "digest", "favorable", "adverse", "opposite")
    assert all(left[k][f] == right[k][f] for k in shared for f in fields)
    return dict(n=len(shared), different_role=[k for k in shared if left[k]["payer"] != right[k]["payer"]],
                different_drop=[k for k in shared if left[k]["drop"] != right[k]["drop"]])


def partition(rows, controls, proof):
    """Separate original seat roles before any counterfactual admission changes."""
    parts = {}
    for second in (False, True):
        for drop in (False, True):
            tag = ("second" if second else "first") + ("/drop" if drop else "/keep")
            part = {k: v for k, v in rows.items() if v["second"] == second and proof[k]["drop"] == drop}
            parts[tag] = dict(loss.summarize(part, controls), ids=sorted(part))
    assert sorted(k for p in parts.values() for k in p["ids"]) == sorted(rows)
    return parts


def attribute(result, ref):
    btc.attribute(result)
    original = m.p.archive(loss.SOURCE, loss.SHA)
    controls = m.p.archive(loss.PAIRS, loss.DIGEST)
    periods = result["periods"]
    result["overlap"] = {label: overlap(periods["primary"][label]["proof"], v["proof"])
                         for label, v in periods["recent"].items()}
    for n, group in periods.items():
        for key, account in group["all"]["accounts"].items():
            clocks = {label: item["accounts"][key] for label, item in group.items()}
            bases = {label: item["base"] for label, item in clocks.items()}
            assert all(base == ref["periods"][n][label]["accounts"][key]["base"] for label, base in bases.items())
            account.update(tiers=tiers.grade(clocks), base_tiers=tiers.grade(bases))
            rows = original["periods"][n]["all"][key]["rows"]
            groups = partition(rows, controls["periods"][n]["rows"], group["all"]["proof"])
            account["original_seats"] = groups
            change = account["influence"]
            dropped = groups["first/drop"]["ids"] + groups["second/drop"]["ids"]
            assert sorted(dropped) == sorted(change["direct"])
            assert isclose(fsum(p["net"] for p in groups.values())+1000, account["base"]["end"], abs_tol=1.e-6)
            assert isclose(fsum(p["points"] for p in groups.values()), account["base"]["max_dd"]*100, abs_tol=1.e-6)
            delta = change["added_net"] + change["common_change"] - change["direct_net"] - change["displaced_net"]
            assert isclose(delta, account["end"]-account["base"]["end"], abs_tol=1.e-6)


def main(root):
    target = root/"okx26-mac-v6-semivariance.json.gz"
    if target.exists():
        raise FileExistsError(target)
    ref = m.p.archive(source.REF, source.SHA)
    coverage = m.p.archive(btc.past.warm.past.SOURCE, btc.past.warm.past.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == ref[k] == coverage[k] for k in ("risk", "versions", "costs"))
    assert ref["windows"] == coverage["windows"] and tuple(ref["keys"]) == btc.lead.cover.KEYS
    assert ref["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(ref["sources"])
    for f in map(Path, (__file__, RULE, tiers.__file__, source.__file__, btc.__file__, btc.joint.__file__, loss.__file__,
                        loss.pairs.__file__, m.__file__, m.RULE, m.src.__file__, m.c.__file__,
                        btc.week.__file__, btc.week.prior.__file__, btc.lead.__file__, btc.past.__file__,
                        h.__file__, h.prior.source.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update({k: ref[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=list(dict.fromkeys([*ref["inputs"], source.SHA])), sources=sources, selection={}, checks={})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", folder/"check"], check=True)
        for n in h.NAMES:
            if n == h.prior.NAME:
                _, (book, market, grid, _, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(n)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
            assert [grid[288], grid[-1]] == result["windows"][n]
            records = coverage["periods"][n]["records"]
            selection, audits = prepare(folder, n, book, market, grid, records, ref)
            result["selection"][n], result["checks"][n] = selection, audits
            print("prepared", n, len(records), flush=True)
        subprocess.run([m.src.VBT, "-m", btc.MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    assert result["runtime"] == ref["runtime"]
    attribute(result, ref)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

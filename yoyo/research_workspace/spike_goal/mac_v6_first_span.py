"""Check the just-closed quote bar before the first Mac payment.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_first_span <directory>
Use only native quote terms and OHLC through the delayed close. The same
logic is applied independently to each control's shifted bar and barriers.
"""
import gzip
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_joint_stop as joint
from . import mac_v6_open_gap as gap

m, h, week, lead, past = joint.m, joint.h, joint.week, joint.lead, joint.past
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_first_span"
RULE = m.RULE.with_name("MacFirstSpan.swift")


def flags(side, low, high, stop, target):
    """Reach either barrier, with equality counted and no attempt to infer order."""
    if (side not in (-1, 1) or not all(isfinite(x) and x > 0 for x in (low, high, stop, target))
            or low > high or side*(target-stop) <= 0):
        raise ValueError("Invalid direction, interval or barriers")
    hit = low <= stop if side == 1 else high >= stop
    first = high >= target if side == 1 else low <= target
    return "both" if hit and first else "stop" if hit else "target" if first else "clear"


def observe(t, times, marks):
    """Previous close and quote bar ending at the actual quote timestamp."""
    if len(times) != 2 or times[1]-times[0] != m.o.FIVE or int(times[1]) != t["time"] or marks.shape != (2, 3):
        raise ValueError("Two consecutive closes required")
    low, high, quote = map(float, marks[-1])
    previous = float(marks[0, 2])
    s, stop, target = t["side"], t["stop"], t["targets"][0]
    if (not isfinite(previous) or previous <= 0 or quote != t["price"] or not low <= quote <= high
            or s*(quote-stop) <= 0 or s*(target-quote) <= 0):
        raise ValueError("Quote or prices outside native contract")
    return dict(i=t["i"], symbol=t["symbol"], model=t["model"], start=int(times[0]), time=t["time"],
                previous=previous, price=quote, low=low, high=high, side=s, stop=stop, target=target,
                reason=flags(s, low, high, stop, target))


def native(actual):
    """Compare provisional levels only after locking the quote-time classification."""
    prefix = m.p.archive(gap.PREFIX, gap.DIGEST)
    assert not prefix["failures"] and actual.keys() == prefix["proof"].keys() and len(actual) == 410
    details = {}
    for k, q in actual.items():
        record = prefix["proof"][k]
        row = record["row"]
        assert (q["start"], q["previous"], q["side"], q["model"], q["symbol"]) == tuple(
            row[f] for f in ("t", "close", "side", "model", "symbol"))
        assert (q["price"], q["time"]) == (record["price"], record["quote"])
        digits = 10 if q["symbol"] == "PEPE-USDT-SWAP" else 7
        assert [round(x*q["price"]/q["price"], digits) for x in record["levels"][:2]] == [q["stop"], q["target"]]
        stop, target = record["at_signal"][:2]
        assert stop == record["levels"][0]
        provisional = flags(q["side"], q["low"], q["high"], stop, target)
        quoted = flags(q["side"], q["low"], q["high"], *record["levels"][:2])
        details[k] = dict(provisional=provisional, quoted=quoted, executable=q["reason"],
                          signal_target=target, quote_target=record["levels"][1])
    return details


def decisions(events, proof, refused):
    """Consume releases before queries. Virtual seats consume capacity but never make a peer."""
    seats, output = {}, []
    for e in events:
        k, s = e["event"], e["symbol"]
        if not e["kind"]:
            if s in seats and seats[s][0] == k:
                del seats[s]
            continue
        first = False
        if s in seats:
            status = "symbol"
        elif len(seats) == 2:
            status = "capacity"
        else:
            first = e["payer"] and not any(paid for _, paid in seats.values())
            if first and proof[k]["reason"] != "clear":
                status = "filtered"
            elif e["payer"] and k in refused:
                status = "budget"
            else:
                status = "funded" if e["payer"] else "virtual"
                seats[s] = k, e["payer"]
        output.append(dict(event=k, i=e["time"], first=first, status=status))
    return output


def compare(folder, rows, tape, grid, bars, refs, proof):
    import pandas as pd

    events = week.prior.stream(rows)
    legs = {r["event"]: r for r in rows}
    assert legs.keys() == proof.keys()
    assert all(proof[k]["i"] == t["i"] and proof[k]["symbol"] == t["symbol"] for k, t in legs.items())
    output, curves = {}, {}
    for key in lead.cover.KEYS:
        fraction, cfg = key.split("@")
        base_nav, _, base = week.account(rows, tape, grid, key, legs, bars)
        week.check_full(base, refs[key], refs[key]["orders"])
        refused = set()
        while True:
            choices = decisions(events, proof, refused)
            expected = {x["event"]: x["status"] for x in choices if x["status"] != "filtered"}
            kept = [t for t in rows if t["event"] in expected]
            scale = int(cfg.split("x")[1])
            nav, nominal, orders, states = m.weights(kept, tape, len(grid), 2, scale, variant=fraction)
            if states == expected:
                break
            k = next(k for k in expected if states.get(k) != expected[k])
            assert expected[k] == "funded" and states[k] == "budget" and k not in refused
            refused.add(k)
        omitted = {v["event"] for v in choices if v["status"] == "filtered"}
        for cut in {v["i"] for v in choices if v["first"]}:
            prefix = [e for e in events if e["time"] <= cut]
            known = {e["event"]: proof[e["event"]] for e in prefix if e["kind"]}
            assert decisions(prefix, known, refused & known.keys()) == [v for v in choices if v["i"] <= cut]
        actual = m.metrics(kept, nav, nominal, orders, states, 2, scale)
        assert not actual["insolvent"]
        actual["orders"] = [dict(v, net=v["risk"]*legs[v["event"]]["pnl"]["net"]) for v in orders]
        actual["intrabar"] = m.intrabar(nav, orders, legs, bars)
        assert actual["intrabar"]["wick_dd"] >= actual["max_dd"]-1.e-9
        actual.update(audit=m.audit(kept, tape, grid, cfg, orders, folder/"risk", folder/"seat", fraction),
                      influence=week.influence(base, actual, omitted), choices=choices,
                      base={k: base[k] for k in ("end", "max_dd", "trades", "win", "components")},
                      passed=week.qualified(actual), stress_passed=week.qualified(actual, stress=True))
        if not omitted:
            week.check_full(actual, refs[key], refs[key]["orders"])
        output[key] = actual
        curves[key], curves[key+"/base"] = nav, base_nav
    ret = pd.DataFrame(curves).vbt.to_returns().vbt.returns(freq="5min")
    values = [output[k[:-5]]["base"] if k.endswith("/base") else output[k] for k in curves]
    np.testing.assert_allclose(ret.total()+1, [v["end"]/m.c.CAPITAL for v in values], atol=1.e-9, rtol=1.e-9)
    np.testing.assert_allclose(-ret.max_drawdown(), [v["max_dd"] for v in values], atol=1.e-8, rtol=0.)
    return output


def prepare(folder, n, book, market, grid, records, expected):
    info = joint.prepare(folder, n, book, market, grid, records, expected)
    clocks = {}
    with np.load(folder/f"{n}-stress.npz", allow_pickle=False) as f:
        prices = dict(f)
    for label, group in m.chain.cc.groups(book["tickets"]):
        proof = clocks[label] = {}
        for t in group:
            k, i = t["event"], t["i"]
            if k in records:
                assert k not in proof and t["time"] == grid[i]
                proof[k] = observe(t, grid[i-1:i+1], prices[t["symbol"]][i-1:i+1, :3])
        raw = json.dumps(list(proof.values()), allow_nan=False).encode()
        assert json.loads(subprocess.check_output([folder/"check"], input=raw)) == [v["reason"] for v in proof.values()]
    assert clocks["all"].keys() == records.keys()
    assert all(v == clocks["all"][k] for k, v in clocks["matched"].items())
    assert clocks["matched"].keys() == clocks["random1"].keys() == clocks["random2"].keys()
    if n == "recent":
        info["native"] = native(clocks["all"])
    (folder/f"{n}-span.gz").write_bytes(m.c.pack(clocks))
    return info


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    first = m.p.archive(h.SOURCE, h.SHA)
    other = m.p.archive(lead.shared.pair.SOURCE, lead.shared.pair.SHA)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == first["runtime"] == other["runtime"]
    periods = {}
    for n in h.NAMES:
        batches = json.loads(gzip.decompress((folder/f"{n}.gz").read_bytes()))
        observed = json.loads(gzip.decompress((folder/f"{n}-span.gz").read_bytes()))
        output = periods[n] = {}
        with np.load(folder/f"{n}-stress.npz", allow_pickle=False) as data:
            bars = dict(data)
        with np.load(folder/f"{n}.npz", allow_pickle=False) as tapes:
            for label, rows in batches.items():
                refs = (first["accounts"][label] if n == h.prior.NAME else
                        {k: v["base"] for k, v in other["periods"][n][label].items()})
                output[label] = dict(proof=observed[label], accounts=compare(folder, rows, tapes[label], tapes["grid"], bars, refs, observed[label]))
        print(n, [round(r["end"], 2) for r in output["all"]["accounts"].values()], flush=True)
    (folder/"output.gz").write_bytes(m.c.pack(dict(runtime=runtime, periods=periods)))


def main(root):
    target = root/"okx26-mac-v6-first-span.json.gz"
    if target.exists():
        raise FileExistsError(target)
    cache = m.p.archive(past.warm.SOURCE, past.warm.SHA)
    coverage = m.p.archive(past.warm.past.SOURCE, past.warm.past.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == cache[k] == coverage[k] for k in ("risk", "versions", "costs"))
    assert cache["windows"] == coverage["windows"] and tuple(cache["keys"]) == lead.cover.KEYS
    assert cache["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(cache["sources"])
    for f in map(Path, (__file__, RULE, joint.__file__, gap.__file__, m.__file__, m.RULE, m.src.__file__, m.c.__file__, week.__file__,
                        week.prior.__file__, lead.__file__, past.__file__, h.__file__, h.prior.source.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update({k: cache[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=list(dict.fromkeys([*cache["inputs"], past.warm.SHA, past.warm.past.SHA, h.SHA,
                                             lead.shared.pair.SHA, gap.DIGEST, m.policy.weeks.SHA])), sources=sources, selection={})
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
            result["selection"][n] = prepare(folder, n, book, market, grid, records, cache["stress_bars"][n])
            print("prepared", n, len(records), flush=True)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    assert result["runtime"] == cache["runtime"]
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

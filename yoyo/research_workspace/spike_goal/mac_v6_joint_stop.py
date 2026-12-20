"""Test simultaneous stop-sized moves at the second Mac admission.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_joint_stop <directory>
Prior M5 closes and original stops are stress inputs only. Neither a subsequent
quote nor an unrealized exit is visible to the admission comparison.
"""
from decimal import Decimal
import gzip
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_peer_lead as lead
from . import mac_v6_settled_return as past

m, h, week = past.m, past.h, lead.week
RULE = m.RULE.with_name("MacJointStop.swift")
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_joint_stop"


def packet(times, prices, at, side, stop):
    """Scale the original stop and 289 closes through this delayed quote to exact integers."""
    if (side not in (-1, 1) or len(prices) != 289 or len(times) != 289 or times[-1] != at
            or not np.all(np.diff(times) == m.o.FIVE) or at % m.o.FIVE):
        raise ValueError("Expected synchronized closed M5 prices")
    series = [Decimal(str(float(x))) for x in [stop, *prices]]
    if not all(x.is_finite() and x > 0 for x in series):
        raise ValueError("Missing original stop or historical prices")
    places = max(0, -min(v.as_tuple().exponent for v in series))
    scale = 10**places
    integers = [int(x*scale) for x in series]
    if max(integers) >= 2**63 or not all(x*scale == i for x, i in zip(series, integers)):
        raise ValueError("Lossy integer scaling")
    return dict(side=side, stop=integers[0], prices=integers[1:], places=places)


def witness(pair):
    """Find the earliest common end and then start. Both directions use their own marks."""
    a, b = pair
    if len(a["prices"]) != len(b["prices"]):
        raise ValueError("Different history lengths")

    def touches(msg):
        values = np.array(msg["prices"], dtype=object)
        # Object products preserve unbounded integer comparisons at exact touches.
        return msg["side"]*(values[:, None]*values[-1]-values[None, :]*msg["stop"]) <= 0

    mask = np.tril(touches(a) & touches(b), k=-1)
    if not mask.any():
        return []
    j, i = np.unravel_index(mask.argmax(), mask.shape)
    return [int(i), int(j)]


def observe(terms, prices, grid, incumbent, incoming):
    a, b = terms[incumbent], terms[incoming]
    at = b["i"]
    assert a["i"] <= at == len(grid)-1 and a["symbol"] != b["symbol"]
    pair = []
    for t in (a, b):
        series = prices[t["symbol"]]
        assert len(series) == len(grid) and series[t["i"]] == t["price"]
        pair.append(packet(grid[-289:], series[-289:], grid[-1], t["side"], t["stop"]))
    match = witness(pair)
    return dict(keep=not match, time=int(grid[-1]), digest=sha256(m.c.pack(pair)).hexdigest(),
                endpoints=[int(grid[-289+i]) for i in match],
                marks=[dict(symbol=t["symbol"], side=t["side"], mark=float(prices[t["symbol"]][-1]),
                            stop=t["stop"], past=[float(prices[t["symbol"]][-289+i]) for i in match])
                       for t in (a, b)]), pair


def decide(events, compare, refused=frozenset()):
    """Use releases as they arrive. Declined requests never displace a live seat."""
    seats, out = {}, []
    for e in events:
        k, s, i = e["event"], e["symbol"], e["time"]
        if not e["kind"]:
            if s in seats and seats[s][0] == k:
                del seats[s]
            continue
        peer = test = None
        if s in seats:
            status = "symbol"
        elif len(seats) == 2:
            status = "capacity"
        else:
            if e["payer"]:
                peer = next((key for key, paid in seats.values() if paid), None)
                if peer:
                    test = compare(peer, k, i)
            if test and not test["keep"]:
                status = "filtered"
            elif e["payer"] and k in refused:
                status = "budget"
            else:
                status = "funded" if e["payer"] else "virtual"
                seats[s] = (k, e["payer"])
        out.append(dict(event=k, i=i, peer=peer, test=test, status=status))
    return out


def compare_book(folder, rows, tape, grid, bars, references, keys):
    import pandas as pd

    events = week.prior.stream(rows)
    legs = {r["event"]: r for r in rows}
    terms = {k: {f: r[f] for f in ("side", "symbol", "price", "i", "stop")} for k, r in legs.items()}
    assert [e["event"] for e in events if e["kind"]] == list(terms)
    assert np.all(np.diff(grid) == m.o.FIVE)
    memo, curves, output = {}, {}, {}

    def query(a, b, i):
        assert terms[b]["i"] == i and terms[a]["i"] <= i
        if (a, b) not in memo:
            selected = {k: terms[k] for k in (a, b)}
            prices = {t["symbol"]: bars[t["symbol"]][:i+1, 2] for t in selected.values()}
            memo[a, b] = observe(selected, prices, grid[:i+1], a, b)
        return memo[a, b][0]

    for key in keys:
        fraction, config = key.split("@")
        base_nav, _, base = week.account(rows, tape, grid, key, legs, bars)
        week.check_full(base, references[key], references[key]["orders"])
        refused = set()
        while True:
            choices = decide(events, query, refused)
            expected = {d["event"]: d["status"] for d in choices if d["status"] != "filtered"}
            kept = [r for r in rows if r["event"] in expected]
            scale = int(config.split("x")[1])
            nav, nominal, orders, actual = m.weights(kept, tape, len(grid), 2, scale, variant=fraction)
            if actual == expected:
                break
            k = next(k for k in expected if actual.get(k) != expected[k])
            assert k not in refused and expected[k] == "funded" and actual[k] == "budget"
            refused.add(k)
        result = m.metrics(kept, nav, nominal, orders, actual, 2, scale)
        assert not result["insolvent"]
        result["orders"] = [dict(o, net=o["risk"]*legs[o["event"]]["pnl"]["net"]) for o in orders]
        result["intrabar"] = m.intrabar(nav, orders, legs, bars)
        assert result["intrabar"]["wick_dd"] >= result["max_dd"]-1.e-9
        cuts = sorted({v["i"] for v in choices if v["test"]})
        for cut in cuts:
            prefix = [e for e in events if e["time"] <= cut]
            known = {e["event"] for e in prefix if e["kind"]}
            assert decide(prefix, query, refused & known) == [v for v in choices if v["i"] <= cut]
        omitted = {d["event"] for d in choices if d["status"] == "filtered"}
        result.update(audit=m.audit(kept, tape, grid, config, orders, folder/"risk", folder/"seat", fraction),
                      influence=week.influence(base, result, omitted), decisions=choices, cuts=cuts,
                      passed=week.qualified(result), stress_passed=week.qualified(result, stress=True),
                      base={k: base[k] for k in ("end", "max_dd", "trades", "win", "components")})
        output[key] = result
        curves[key], curves[key+"/base"] = nav, base_nav
    packet_data = [pair for test, pair in memo.values()]
    native = json.loads(subprocess.check_output([folder/"joint"], input=json.dumps(packet_data).encode()))
    assert len(native) == len(memo)
    for (test, _), indexes in zip(memo.values(), native):
        assert test["endpoints"] == [test["time"]+(i-288)*m.o.FIVE for i in indexes]
    ret = pd.DataFrame(curves).vbt.to_returns().vbt.returns(freq="5min")
    stats = [output[k[:-5]]["base"] if k.endswith("/base") else output[k] for k in curves]
    np.testing.assert_allclose(ret.total()+1, [v["end"]/m.c.CAPITAL for v in stats], atol=1.e-9, rtol=1.e-9)
    np.testing.assert_allclose(-ret.max_drawdown(), [v["max_dd"] for v in stats], atol=1.e-8, rtol=0.)
    return output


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
        output = periods[n] = {}
        with np.load(folder/f"{n}-stress.npz", allow_pickle=False) as data:
            bars = dict(data)
        with np.load(folder/f"{n}.npz", allow_pickle=False) as tapes:
            for label, rows in batches.items():
                refs = (first["accounts"][label] if n == h.prior.NAME else
                        {k: v["base"] for k, v in other["periods"][n][label].items()})
                output[label] = compare_book(folder, rows, tapes[label], tapes["grid"], bars, refs, lead.cover.KEYS)
        print(n, [round(r["end"], 2) for r in output["all"].values()], flush=True)
    (folder/"output.gz").write_bytes(m.c.pack(dict(runtime=runtime, periods=periods)))


def prepare(folder, n, book, market, grid, records, expected):
    """Retain every post-rotation quote, including virtual reservations and unmatched events."""
    proof = {k: dict(keep=True) for k in records}
    info = past.pack(folder, n, book, market, grid, expected, records, proof)
    batches = json.loads(gzip.decompress((folder/f"{n}.gz").read_bytes()))
    original = dict(m.chain.cc.groups(book["tickets"]))
    rows = {}
    for label, group in batches.items():
        index = {t["event"]: t for t in original[label]}
        rows[label] = group["rows"]
        for r in rows[label]:
            k = r["event"]
            t = index[k]
            assert (r["i"], r["price"], r["payer"]) == (t["i"], t["price"], records[k]["payer"])
            assert t["price"] == market[t["symbol"]][0][t["i"]]
            assert isclose(t["side"]*(t["price"]-t["stop"]), t["risk"])
            r.update(side=t["side"], stop=t["stop"], release=group["legs"][k]["release"])
    (folder/f"{n}.gz").write_bytes(m.c.pack(rows))
    return {k: info[k] for k in ("original", "payers", "missing")}


def main(root):
    target = root/"okx26-mac-v6-joint-stop.json.gz"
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
    for f in map(Path, (__file__, RULE, m.__file__, m.RULE, m.src.__file__, m.c.__file__, week.__file__,
                        week.prior.__file__, lead.__file__, past.__file__, h.__file__, h.prior.source.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update({k: cache[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=list(dict.fromkeys([*cache["inputs"], past.warm.SHA, past.warm.past.SHA, h.SHA,
                                             lead.shared.pair.SHA, m.policy.weeks.SHA])), sources=sources, selection={})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", folder/"joint"], check=True)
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

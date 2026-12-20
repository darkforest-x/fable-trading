"""Let a second same-side payer compete against the funded incumbent.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_peer_lead <directory>
Use completed quotes on each clock from the incumbent entry onward. Rejected
bids never reserve a seat. Original virtual reservations remain in force.
"""
from decimal import Decimal, localcontext
from fractions import Fraction
import gzip
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_settlement_move as shared

m, history, week, cover = shared.m, shared.history, shared.week, shared.cover
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_peer_lead"
RULE = m.RULE.with_name("MacPeerLead.swift")


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacPeerLead].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.keep }))
""")
    exe = folder/"lead"
    subprocess.run(["swiftc", "-O", RULE, main, "-o", exe], check=True)
    return exe


def measure(a, b, prices, at, exact=False):
    """Compare only the incumbent entry close and both prices at this delayed close."""
    i, s, other = a["i"], a["side"], b["side"]
    if s not in (-1, 1) or other not in (-1, 1) or a["symbol"] == b["symbol"] or not i <= at == b["i"]:
        raise ValueError("Need distinct coins and a current quote at or after incumbent entry")
    test = dict(since=i, incumbent=s, candidate=other, marks=None)
    if s != other:
        return dict(test, reason="opposite", keep=True)
    x, y = (prices[t["symbol"]][:at+1] for t in (a, b))
    assert len(x) == len(y) == at+1 and x[i] == a["price"] and y[at] == b["price"]
    values = [float(x[i]), float(x[at]), float(y[i]), float(y[at])]
    if not all(isfinite(v) and v > 0 for v in values):
        return dict(test, reason="missing", keep=False)
    test["marks"] = [format(Decimal(str(v)), "f") for v in values]
    if exact:
        left, right, start, end = map(Fraction, test["marks"])
        difference = s*(end/start-right/left)
    else:
        with localcontext() as ctx:
            ctx.prec = 48
            left, right, start, end = map(Decimal, test["marks"])
            difference = s*(end*left-right*start)
    kind = "tie" if difference == 0 else "lead" if difference > 0 else "lag"
    return dict(test, reason=kind, keep=difference > 0)


def decide(events, terms, prices, refused=frozenset(), exact=False):
    """Release final receipts first and preserve native priority among simultaneous quotes."""
    seats, records = {}, []
    for event in events:
        key, symbol, at = event["event"], event["symbol"], event["time"]
        if not event["kind"]:
            if symbol in seats and seats[symbol][0] == key:
                del seats[symbol]
            continue
        peer, test = None, None
        if symbol in seats:
            status = "symbol"
        elif len(seats) == 2:
            status = "capacity"
        else:
            if event["payer"]:
                peer = next((k for k, funded in seats.values() if funded), None)
                if peer is not None:
                    test = measure(terms[peer], terms[key], prices, at, exact)
            if test and not test["keep"]:
                status = "filtered"
            elif event["payer"] and key in refused:
                status = "budget"
            else:
                status = "funded" if event["payer"] else "virtual"
                seats[symbol] = key, event["payer"]
        records.append(dict(event=key, i=at, peer=peer, test=test, status=status))
    return records


def route(events, terms, prices, rows, tape, size, scale, fraction):
    """Only a confirmed first budget rejection can change the remaining event sequence."""
    refused = set()
    while True:
        decisions = decide(events, terms, prices, refused)
        expected = {r["event"]: r["status"] for r in decisions if r["status"] != "filtered"}
        kept = [r for r in rows if r["event"] in expected]
        ledger = m.weights(kept, tape, size, 2, scale, variant=fraction)
        actual = ledger[-1]
        if actual == expected:
            return decisions, kept, ledger
        key = next(k for k in expected if expected[k] != actual.get(k))
        assert key not in refused and expected[key] == "funded" and actual[key] == "budget"
        refused.add(key)


def verify(events, terms, prices, decisions, exe):
    """Clip prices, contract identities, final releases and prior budget notices at every comparison."""
    cuts = sorted({r["i"] for r in decisions if r["test"]})
    for cut in cuts:
        visible = [e for e in events if e["time"] <= cut]
        bids = {e["event"]: terms[e["event"]] for e in visible if e["kind"]}
        marks = {s: arr[:cut+1] for s, arr in prices.items()}
        past = [r for r in decisions if r["i"] <= cut]
        rejected = {r["event"] for r in past if r["status"] == "budget"}
        assert decide(visible, bids, marks, rejected, True) == past
    tests = [r["test"] for r in decisions if r["test"]]
    packet = [{k: t[k] for k in ("incumbent", "candidate", "marks")} for t in tests]
    native = json.loads(subprocess.check_output([exe], input=json.dumps(packet, allow_nan=False).encode()))
    assert native == [t["keep"] for t in tests]
    return cuts


def compare(rows, tape, grid, bars, references, folder):
    import pandas as pd
    import vectorbt as vbt

    points = {k: v[:, 2] for k, v in bars.items()}
    events = week.prior.stream(rows)
    terms = {r["event"]: {k: r[k] for k in ("i", "price", "side", "symbol")} for r in rows}
    legs = {r["event"]: r for r in rows}
    assert [e["event"] for e in events if e["kind"]] == list(terms) and len(terms) == len(rows)
    output, curves = {}, {}
    for key in cover.KEYS:
        fraction, config = key.split("@")
        scale = int(config.split("x")[1])
        base_nav, _, baseline = week.account(rows, tape, grid, key, legs, bars)
        week.check_full(baseline, references[key], references[key]["orders"])
        choices, kept, (nav, nominal, orders, status) = route(events, terms, points, rows, tape, len(grid), scale, fraction)
        cuts = verify(events, terms, points, choices, folder/"lead")
        result = m.metrics(kept, nav, nominal, orders, status, 2, scale)
        assert not result["insolvent"]
        result["audit"] = m.audit(kept, tape, grid, config, orders, folder/"risk", folder/"seat", fraction)
        result["orders"] = [dict(o, net=o["risk"]*legs[o["event"]]["pnl"]["net"]) for o in orders]
        result["intrabar"] = m.intrabar(nav, orders, legs, bars)
        assert result["intrabar"]["wick_dd"] >= result["max_dd"]-1.e-9
        result.update(passed=week.qualified(result), stress_passed=week.qualified(result, stress=True))
        removed = {r["event"] for r in choices if r["status"] == "filtered"}
        result.update(influence=week.influence(baseline, result, removed), decisions=choices, cuts=cuts,
                      before={k: baseline[k] for k in ("trades", "win", "end", "max_dd", "components")})
        output[key] = result
        curves[key], curves[key+"/base"] = nav, base_nav
    frame = pd.DataFrame(curves)
    ret = frame.vbt.to_returns().vbt.returns(freq="5min")
    stats = [output[k.split("/base")[0]]["before"] if k.endswith("/base") else output[k] for k in curves]
    np.testing.assert_allclose(ret.total()+1, [v["end"]/m.c.CAPITAL for v in stats], rtol=1.e-9, atol=1.e-9)
    np.testing.assert_allclose(-ret.max_drawdown(), [v["max_dd"] for v in stats], rtol=0., atol=1.e-8)
    return output


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    earlier = m.p.archive(history.SOURCE, history.SHA)
    old = m.p.archive(shared.pair.SOURCE, shared.pair.SHA)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == earlier["runtime"] == old["runtime"]
    periods = {}
    for name in history.NAMES:
        rows = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
        output = periods[name] = {}
        with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as file:
            bars = dict(file)
        with np.load(folder/f"{name}.npz", allow_pickle=False) as tapes:
            for label in history.CLOCKS:
                if name == history.prior.NAME:
                    refs = earlier["accounts"][label]
                else:
                    refs = {k: v["base"] for k, v in old["periods"][name][label].items()}
                output[label] = compare(rows[label], tapes[label], tapes["grid"], bars, refs, folder)
        print(name, [round(r["end"], 2) for r in output["all"].values()], flush=True)
    (folder/"output.gz").write_bytes(m.c.pack(dict(runtime=runtime, periods=periods)))


def prepare(folder, name, book, proof, market, grid, closed, obs, expected):
    paid = m.policy.shadow.labels(book, proof)
    choices = m.rule.clock.select(proof, closed, obs)
    allowed = {k for k, v in choices.items() if v["allowed"]}
    full = m.rule.source.pc.subset(book, allowed)
    assert m.ranges((None, None, None, market, grid), folder, name) == expected
    assert np.all(np.diff(grid) == m.o.FIVE)
    groups = dict(m.chain.cc.groups(full["tickets"]))
    history.prior.early.paired(groups)
    history.prior.early.paired({l: [t for t in ts if t["event"] in paid] for l, ts in groups.items()})
    alt = {m.chain.cap.key(t): t for t in full["alternative"]}
    rows, tapes = {}, dict(grid=grid)
    for label, items in groups.items():
        adverse = m.chain.cap.downside(items, alt)
        assert len(items) == len(adverse) and all(a is b for a, b in zip(items, adverse))
        rows[label], tapes[label] = m.src.pack_rows(items, paid, market, grid)
        index = {t["event"]: t for t in items}
        for row in rows[label]:
            t = index[row["event"]]
            row.update(side=t["side"], release=[v["j"] for v in t["legs"]])
            assert row["last"] == max(row["release"])
    (folder/f"{name}.gz").write_bytes(m.c.pack(rows))
    np.savez(folder/f"{name}.npz", **tapes)
    return dict(total=len(proof), allowed=len(allowed), paid=len(allowed & paid), matched=len(groups["matched"]))


def main(root):
    target = root/"okx26-mac-v6-peer-lead.json.gz"
    if target.exists():
        raise FileExistsError(target)
    earlier = m.p.archive(history.SOURCE, history.SHA)
    old = m.p.archive(shared.pair.SOURCE, shared.pair.SHA)
    base = m.frozen.extra.frozen
    ref = m.p.archive(base.SOURCE, base.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    fixed = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(earlier[k] == old[k] == result[k] for k in ("risk", "versions", "costs"))
    assert tuple(old["keys"]) == cover.KEYS and result["costs"] == [m.c.MAKER, m.c.TAKER, m.c.SLIP]
    files = [Path(f) for f in (__file__, RULE, shared.__file__, week.__file__, week.prior.__file__, m.__file__, m.RULE,
                               m.src.__file__, m.c.__file__, m.rule.clock.__file__, m.policy.shadow.__file__)]
    # The later archive added an opt-in no-relay mode. Require exact baseline
    # parity in every cell before using its current default sizing code.
    archive = week.prior.ceiling
    control = m.p.archive(archive.REFERENCE, archive.DIGEST)
    assert all(control["periods"][n][c][k]["base"] == old["periods"][n][c][k]["base"]
               for n in old["periods"] for c in cover.CLOCKS for k in cover.KEYS)
    assert all(control["sources"][f.name] == m.o.sha(f) for f in files if f.name in control["sources"])
    result.update(windows={**earlier["windows"], **old["windows"]}, keys=cover.KEYS, locked=cover.KEYS[1],
                  sources={**control["sources"], **{p.name: m.o.sha(p) for p in files}},
                  inputs=list(dict.fromkeys([*old["inputs"], shared.pair.SHA, archive.DIGEST, history.SHA, m.rule.clock.SHA,
                                              base.SHA, m.policy.weeks.SHA])), selection={},
                  stress_bars={history.prior.NAME: earlier["stress_bars"], **old["stress_bars"]},
                  swift_version=subprocess.check_output(["swiftc", "--version"], text=True))
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        obs = m.rule.clock.build(folder)
        build(folder)
        for name in history.NAMES:
            if name == history.prior.NAME:
                _, (book, market, grid, prior, _) = history.prior.source.earlier()
                proof = prior["proof"]
                assert proof == earlier["proof"]
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
                proof = ref["periods"][name]["proof"]
            result["selection"][name] = prepare(folder, name, book, proof, market, grid, closed, obs,
                                                 result["stress_bars"][name])
            print(name, result["selection"][name]["paid"], flush=True)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

"""Check static first-target net room with the original fee-only runner protection.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_protected_room <directory>
A quote-only cost comparison. Do not assume an exit will occur. Use the
original native receipts, realized funding and marks for every account.
"""
from decimal import Decimal, localcontext
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_runner_order as runner
from . import mac_v6_settlement_move as shared

m, cover, week, history = shared.m, shared.cover, shared.week, shared.history
RULE = m.RULE.with_name("MacProtectedRoom.swift")


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacProtectedRoom].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.keep }))
""")
    exe = folder/"room"
    subprocess.run(["swiftc", "-O", RULE, main, "-o", exe], check=True)
    return exe


def quoted(symbol, side, price, first, second):
    """Two equal halves at the current delayed quote, before any future settlement."""
    if side not in (-1, 1) or min(price, first) <= 0 or side*(first-price) <= 0:
        raise ValueError("Incorrect direction or first target")
    if second is not None and (second <= 0 or side*(second-first) < 0):
        raise ValueError("Invalid second target order")
    tick, level = runner.protection(symbol, price, side)
    same = second == first
    with localcontext() as ctx:
        ctx.prec = 48
        entry, target, protected, maker, taker, slip = [Decimal(str(x)) for x in
            (price, first, level, m.c.MAKER, m.c.TAKER, m.c.SLIP)]
        step = Decimal(str(tick))
        fee_price = entry*(1+side*taker)/(1-side*taker)
        assert 0 <= side*(protected-fee_price) < step and protected % step == 0
        opening = entry*(taker+slip)
        a = side*(target-entry)-opening-target*maker
        b = a if same else side*(protected-entry)-opening-protected*(taker+slip)
        net = (a+b)/2
        message = dict(price=format(entry, "f"), first=format(target, "f"), protection=format(protected, "f"),
                       side=side, same=same, maker=str(maker), taker=str(taker), slip=str(slip))
        return dict(message=message, tp2=second, first_net=float(a), other_net=float(b), net=float(net),
                    bps=float(net*10000/entry), keep=net > 0)


def screen(items, market, grid, exe):
    evidence = {}
    for t in sorted(items, key=m.frozen.exact.limit.order):
        key, i = t["event"], t["i"]
        assert key not in evidence and int(grid[i]) == t["time"]
        mark = float(market[t["symbol"]][0][:i+1][-1])
        assert mark == t["price"]
        evidence[key] = dict(quoted(t["symbol"], t["side"], mark, *t["targets"]), symbol=t["symbol"],
                             model=t["model"], time=t["time"])
    messages = [r["message"] for r in evidence.values()]
    flags = [r["keep"] for r in evidence.values()]
    for size in (len(messages)//2, len(messages)):
        packet = json.dumps(messages[:size], allow_nan=False).encode()
        assert json.loads(subprocess.check_output([exe], input=packet)) == flags[:size]
    return evidence


def prepare(folder, name, book, proof, market, grid, closed, obs, exe, expected):
    payers = m.policy.shadow.labels(book, proof)
    choices = m.rule.clock.select(proof, closed, obs)
    allowed = {k for k, v in choices.items() if v["allowed"]}
    selected = m.rule.source.pc.subset(book, allowed)
    assert m.ranges((None, None, None, market, grid), folder, name) == expected
    groups = dict(m.chain.cc.groups(selected["tickets"]))
    history.prior.early.paired(groups)
    history.prior.early.paired({c: [t for t in ts if t["event"] in payers] for c, ts in groups.items()})
    alt = {m.chain.cap.key(t): t for t in selected["alternative"]}
    output, details, arrays = {}, {}, dict(grid=grid)
    for label, items in groups.items():
        tests = screen(items, market, grid, exe)
        retained = [t for t in items if tests[t["event"]]["keep"]]
        adverse = m.chain.cap.downside(retained, alt)
        assert len(adverse) == len(retained) and all(a is b for a, b in zip(retained, adverse))
        rows, arrays[label] = m.src.pack_rows(retained, payers, market, grid)
        legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                 release=[v["j"] for v in t["legs"]]) for t in retained}
        output[label] = dict(rows=rows, legs=legs, original=len(items), payers=len(payers & legs.keys()))
        details[label] = dict(proof=tests, paid=sorted(tests.keys() & payers))
    (folder/f"{name}.gz").write_bytes(m.c.pack(output))
    np.savez(folder/f"{name}.npz", **arrays)
    return dict(total=len(proof), allowed=len(allowed), eligible=len(payers & allowed),
                kept=len(output["all"]["legs"]), clocks=details)


def main(root):
    target = root/"okx26-mac-v6-protected-room.json.gz"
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
    files = [Path(f) for f in (__file__, RULE, shared.__file__, runner.__file__, week.__file__, week.prior.__file__, m.__file__, m.RULE,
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
        obs, exe = m.rule.clock.build(folder), build(folder)
        for name in history.NAMES:
            if name == history.prior.NAME:
                _, (book, market, grid, prior, _) = history.prior.source.earlier()
                proof = prior["proof"]
                assert proof == earlier["proof"]
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
                proof = ref["periods"][name]["proof"]
            result["selection"][name] = prepare(folder, name, book, proof, market, grid, closed, obs, exe,
                                                 result["stress_bars"][name])
            print(name, result["selection"][name]["kept"], flush=True)
        subprocess.run([m.src.VBT, "-m", shared.MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

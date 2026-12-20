"""Compare both posted net limits with the full initial stopped loss.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_target_cover <directory>
Use the delayed entry quote and the original order levels. No threshold
search. This calculation neither predicts nor replaces the actual exits.
"""
from decimal import Decimal, localcontext
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_room_grid as panel

m, history, shared = panel.m, panel.h, panel.room.shared
RULE = m.RULE.with_name("MacTargetCover.swift")


def build(folder):
    main = folder/"main.swift"
    main.write_text("""import Foundation
let data = FileHandle.standardInput.readDataToEndOfFile()
let rows = try JSONDecoder().decode([MacTargetCover].self, from: data)
FileHandle.standardOutput.write(try JSONEncoder().encode(rows.map { $0.keep }))
""")
    exe = folder/"target-cover"
    subprocess.run(["swiftc", "-O", RULE, main, "-o", exe], check=True)
    return exe


def coverage(side, price, stop, first, second):
    """Two observed limit levels and stop at the current delayed quote, before funding."""
    if (side not in (1, -1) or second is None or min(price, stop, first, second) <= 0
            or side*(price-stop) <= 0 or side*(first-price) <= 0 or side*(second-first) < 0):
        raise ValueError("Require a valid native stop and two ordered targets")
    fields = dict(price=price, stop=stop, first=first, second=second,
                  maker=m.c.MAKER, taker=m.c.TAKER, slip=m.c.SLIP)
    with localcontext() as ctx:
        ctx.prec = 48
        message = {k: format(Decimal(str(v)), "f") for k, v in fields.items()}
        entry, initial, a, b, maker, taker, slip = map(Decimal, message.values())
        opening = entry*(taker+slip)
        gain = sum(side*(limit-entry)-opening-maker*limit for limit in (a, b))/2
        loss = side*(entry-initial)+opening+initial*(taker+slip)
        return dict(message=dict(message, side=side), gain=float(gain), loss=float(loss),
                    ratio=float(gain/loss), keep=gain >= loss)


def screen(items, market, grid, exe):
    proof = {}
    for t in sorted(items, key=m.frozen.exact.limit.order):
        k, i = t["event"], t["i"]
        assert k not in proof and grid[i] == t["time"]
        price = float(market[t["symbol"]][0][:i+1][-1])
        assert price == t["price"] and t["side"]*(price-t["stop"]) == t["risk"]
        decision = coverage(t["side"], price, t["stop"], *t["targets"])
        proof[k] = dict(decision, model=t["model"], symbol=t["symbol"], time=t["time"])
    messages = [q["message"] for q in proof.values()]
    expected = [q["keep"] for q in proof.values()]
    for n in (len(proof)//2, len(proof)):
        payload = json.dumps(messages[:n], allow_nan=False).encode()
        assert json.loads(subprocess.check_output([exe], input=payload)) == expected[:n]
    return proof


def prepare(folder, name, book, cache, market, grid, exe):
    # Recover the original candidate sets, including all earlier room rejections.
    clocks = cache["selection"][name]["clocks"]
    original = set(clocks["all"]["proof"])
    subset = m.rule.source.pc.subset(book, original)
    assert m.ranges((None, None, None, market, grid), folder, name) == cache["stress_bars"][name]
    groups = dict(m.chain.cc.groups(subset["tickets"]))
    history.prior.early.paired(groups)
    alt = {m.chain.cap.key(t): t for t in subset["alternative"]}
    data, arrays, details = {}, dict(grid=grid), {}
    for label in history.CLOCKS:
        items = groups[label]
        prior, paid = clocks[label]["proof"], set(clocks[label]["paid"])
        proof = screen(items, market, grid, exe)
        assert proof.keys() == prior.keys() and paid <= proof.keys()
        for k, t in proof.items():
            assert all(t[u] == prior[k][u] for u in ("time", "symbol", "model"))
            assert all(t["message"][u] == prior[k]["message"][u] for u in ("side", "price", "first"))
            assert float(t["message"]["second"]) == prior[k]["tp2"]
        retained = [t for t in items if proof[t["event"]]["keep"]]
        adverse = m.chain.cap.downside(retained, alt)
        assert len(adverse) == len(retained) and all(a is b for a, b in zip(retained, adverse))
        rows, arrays[label] = m.src.pack_rows(retained, paid, market, grid)
        legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                 release=[z["j"] for z in t["legs"]]) for t in retained}
        data[label] = dict(rows=rows, legs=legs, original=len(items), payers=len(paid & legs.keys()))
        details[label] = dict(proof=proof, paid=sorted(paid))
    (folder/f"{name}.gz").write_bytes(m.c.pack(data))
    np.savez(folder/f"{name}.npz", **arrays)
    return dict(total=cache["selection"][name]["total"], allowed=len(original),
                kept=len(data["all"]["rows"]), clocks=details)


def main(root):
    target = root/"okx26-mac-v6-target-cover.json.gz"
    if target.exists():
        raise FileExistsError(target)
    cache = m.p.archive(panel.SOURCE, panel.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == cache[k] for k in ("risk", "costs", "versions"))
    assert tuple(cache["keys"]) == shared.cover.KEYS and cache["locked"] == shared.cover.KEYS[1]
    assert cache["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    files = (m.__file__, m.src.__file__, m.c.__file__, m.RULE, shared.__file__, shared.week.__file__)
    assert all(cache["sources"][p.name] == m.o.sha(p) for p in map(Path, files))
    sources = dict(cache["sources"])
    for p in map(Path, (__file__, RULE, panel.__file__)):
        sources[p.name] = m.o.sha(p)
    result.update({k: cache[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=[*cache["inputs"], panel.SHA], sources=sources, selection={})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        exe = build(folder)
        for name in history.NAMES:
            if name == history.prior.NAME:
                _, (book, market, grid, _, _) = history.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
            assert [grid[288], grid[-1]] == result["windows"][name]
            info = prepare(folder, name, book, cache, market, grid, exe)
            result["selection"][name] = info
            print(name, info["allowed"], info["kept"], flush=True)
        subprocess.run([m.src.VBT, "-m", shared.MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    assert result["runtime"] == cache["runtime"]
    for n, period in result["periods"].items():
        for label, data in period.items():
            for key, v in data["accounts"].items():
                assert v["base"] == cache["periods"][n][label]["accounts"][key]["base"]
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

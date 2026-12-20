"""Compare protected first-target room to one previously observed adverse debit.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_room_debit <directory>
Static quote stress only. Controls query their own strictly prior settlement.
No additional debit enters the historical native account.
"""
from bisect import bisect_left
from decimal import Decimal, localcontext
import gzip
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_room_grid as panel
from . import mac_v6_settled_return as past

m, h, room = panel.m, panel.h, panel.room
RULE = m.RULE.with_name("MacRoomDebit.swift")
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_room_debit"
PRIOR = m.p.ROOT/"exp-spike-mac-v6-settled-return-okx26-20261220-v1"/"okx26-mac-v6-settled-return.json.gz"
SHA = "913aca870c9cb93f447129373fe5e6e690575b2977ac9c91de1b1382f9d9f8ba"


def build(folder):
    exe = folder/"room-debit"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return exe


def stress(msg, history, at):
    """Exact per-unit terms for two equal halves, with no credit from a negative charge."""
    side = msg["side"]
    if side not in (-1, 1) or not history:
        raise ValueError("Missing direction or history")
    stamp, rate = history[-1]
    if not 0 < at-stamp <= past.MAX_GAP or not isfinite(rate):
        raise ValueError("Unpublished or stale funding")
    with localcontext() as ctx:
        ctx.prec = 48
        price, target, level, maker, taker, slip = [Decimal(msg[k]) for k in
            ("price", "first", "protection", "maker", "taker", "slip")]
        assert tuple(map(float, (maker, taker, slip))) == (m.c.MAKER, m.c.TAKER, m.c.SLIP)
        movement = side*(target-price)
        limit = movement-target*maker
        runner = limit if msg["same"] else side*(level-price)-level*(taker+slip)
        net = (limit+runner)/2-price*(taker+slip)
        debit = price*max(Decimal(0), side*Decimal(str(rate)))
        return dict(signal=at, settlement=stamp, rate=rate, debit=float(debit), net=float(net),
                    before=net > 0, keep=net > debit, residual=float(net-debit))


def screen(clock, ticks, labels, exe):
    decisions, payload = {}, []
    for k, row in sorted(clock["proof"].items(), key=lambda item: (item[1]["time"], item[0])):
        s, at, q = row["symbol"], row["time"]-m.o.FIVE, row["message"]
        j = bisect_left(ticks[s], (at,))
        answer = stress(q, ticks[s][:j], at)
        assert answer["before"] == row["keep"] and answer["net"] == row["net"]
        if labels is not None:
            ref = labels[k]
            assert (s, at, q["side"], answer["settlement"], answer["rate"]) == (
                ref["symbol"], ref["signal"], ref["side"], ref["settlement"], ref["rate"])
            assert (k in clock["paid"]) == ref["payer"] == (answer["debit"] > 0)
        assert not answer["keep"] or answer["before"]
        decisions[k] = dict(answer, symbol=s, side=q["side"])
        payload.append(dict(q, rate=format(Decimal(str(answer["rate"])), "f"),
                            signal=at, settlement=answer["settlement"]))
    flags = [v["keep"] for v in decisions.values()]
    for length in (len(payload)//2, len(payload)):
        raw = json.dumps(payload[:length], allow_nan=False).encode()
        assert json.loads(subprocess.check_output([exe], input=raw)) == flags[:length]
    removed = sorted(k for k, t in decisions.items() if t["before"] != t["keep"])
    return dict(proof=decisions, removed=removed, kept=sum(flags))


def prepare(folder, n, book, market, grid, original, decisions):
    old = original["selection"][n]["clocks"]
    assert m.ranges((None, None, None, market, grid), folder, n) == original["stress_bars"][n]
    selected = m.rule.source.pc.subset(book, set(old["all"]["proof"]))
    groups = dict(m.chain.cc.groups(selected["tickets"]))
    h.prior.early.paired(groups)
    alt = {m.chain.cap.key(t): t for t in selected["alternative"]}
    packed, arrays = {}, dict(grid=grid)
    for l, label in decisions.items():
        if not label["removed"]:
            continue
        eligible = set(old[l]["paid"])
        details = old[l]["proof"]
        assert {t["event"] for t in groups[l]} == details.keys()
        items = []
        for t in groups[l]:
            k, i, s = t["event"], t["i"], t["symbol"]
            assert t["time"] == grid[i] == details[k]["time"]
            assert t["price"] == market[s][0][i]
            assert room.quoted(s, t["side"], t["price"], *t["targets"])["message"] == details[k]["message"]
            if label["proof"][k]["keep"]:
                items.append(t)
        assert all(x is y for x, y in zip(items, m.chain.cap.downside(items, alt), strict=True))
        rows, arrays[l] = m.src.pack_rows(items, eligible, market, grid)
        legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                 release=[v["j"] for v in t["legs"]]) for t in items}
        assert len(rows) == label["kept"] == len(legs)
        packed[l] = dict(rows=rows, legs=legs, original=len(groups[l]), payers=len(eligible & legs.keys()))
    (folder/f"{n}.gz").write_bytes(m.c.pack(packed))
    np.savez(folder/f"{n}.npz", **arrays)


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    old = m.p.archive(panel.SOURCE, panel.SHA)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == old["runtime"]
    output = {}
    for n in h.NAMES:
        if not (folder/f"{n}.gz").exists():
            continue
        groups = json.loads(gzip.decompress((folder/f"{n}.gz").read_bytes()))
        with np.load(folder/f"{n}-stress.npz", allow_pickle=False) as saved:
            bars = dict(saved)
        with np.load(folder/f"{n}.npz", allow_pickle=False) as arrays:
            output[n] = {l: room.shared.matrix(g, arrays[l], arrays["grid"], bars,
                                               old["periods"][n][l]["accounts"], folder) for l, g in groups.items()}
    (folder/"output.gz").write_bytes(m.c.pack(output))

def main(root):
    target = root/"okx26-mac-v6-room-debit.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(panel.SOURCE, panel.SHA)
    earlier = m.p.archive(PRIOR, SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    rates, inputs = past.load_rates()
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == old[k] == earlier[k] for k in ("risk", "costs", "versions"))
    assert old["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(old["sources"])
    for f in map(Path, (__file__, RULE, room.__file__, room.RULE, room.shared.__file__,
                        m.__file__, m.c.__file__, m.RULE, m.src.__file__, past.__file__, panel.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    fields = ("keys", "locked", "windows", "stress_bars", "swift_version", "runtime")
    assert all(old[k] == earlier[k] for k in fields)
    result.update({k: old[k] for k in fields})
    result.update(inputs=list(dict.fromkeys([*old["inputs"], *inputs, panel.SHA, SHA])),
                  sources=sources, selection={}, reused=[], changed=[])
    with tempfile.TemporaryDirectory() as tmp:
        folder, updated = Path(tmp), {}
        exe = build(folder)
        for n in h.NAMES:
            origin = old["selection"][n]["clocks"]
            start_ms, end_ms = old["windows"][n]
            ticks = {s: past.ticks(rates[n][s]["ticks"], [], start_ms, end_ms)
                     for s in sorted({r["symbol"] for r in origin["all"]["proof"].values()})}
            labels = earlier["selection"][n]["proof"]
            chosen = result["selection"][n] = {}
            for l in h.CLOCKS:
                item = chosen[l] = screen(origin[l], ticks, labels if l in ("all", "matched") else None, exe)
                result["changed" if item["removed"] else "reused"].append([n, l])
            print(n, [len(chosen[l]["removed"]) for l in h.CLOCKS], flush=True)
            if not any(v["removed"] for v in chosen.values()):
                continue
            if n == h.prior.NAME:
                _, (book, market, grid, _, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(n)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
            prepare(folder, n, book, market, grid, old, chosen)
        if result["changed"]:
            m.swift(folder)
            m.policy.shadow.seat.build(folder)
            subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
            updated = json.loads(gzip.decompress((folder/"output.gz").read_bytes()))
        assert sorted(result["changed"]) == sorted([n, l] for n, g in updated.items() for l in g)
    for n in h.NAMES:
        group = result["periods"][n] = {}
        for l in h.CLOCKS:
            before = old["periods"][n][l]
            row = group[l] = updated.get(n, {}).get(l, before)
            assert row["kept"] == result["selection"][n][l]["kept"]
            removed = result["selection"][n][l]["removed"]
            assert before["kept"]-row["kept"] == len(removed)
            if removed:
                assert all(not set(removed).intersection(r["event"] for r in t["orders"])
                           for t in row["accounts"].values())
            else:
                assert row == before
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

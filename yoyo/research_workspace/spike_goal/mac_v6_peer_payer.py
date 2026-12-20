"""Test same-side payer confirmation of reserved receivers on the locked Mac account.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_peer_payer <directory>
Decisions use quote and final release messages only. The separate hindsight
bound never supplies a decision. Use unchanged signed Nautilus half-leg tapes.
"""
import gzip
import json
from math import fsum, isclose, prod
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_second_ceiling as ceiling

m, cover = ceiling.m, ceiling.cover
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_peer_payer"


def sponsors(rows, *, through=None):
    """At the delayed quote use side and funding sign observed before confirmation.

    Sort exits first. A receiver can only use a strictly earlier payer which
    is still open on the same clock. An added receiver can never confirm a peer.
    """
    events = []
    for t in rows:
        if through is not None and t["i"] > through:
            continue
        k = t["event"]
        events.append((t["i"], 1, -t["score"], k, t["symbol"], t["sign"], t["side"]))
        if through is None or t["last"] <= through:
            events.append((t["last"], 0, 0, k, t["symbol"], 0, 0))
    active, extra = {}, {}
    for at, quote, _, k, s, sign, side in sorted(events):
        if not quote:
            if s in active and active[s][0] == k:
                del active[s]
            continue
        if s in active or len(active) == 2:
            continue
        if sign < 0 and active:
            (peer, start, paid, direction), = active.values()
            if paid > 0 and direction == side and start < at:
                extra[k] = peer
        active[s] = (k, at, sign, side)
    return extra


def payment(rows, extra):
    return [dict(t, payer=t["sign"] > 0 or t["event"] in extra) for t in rows]


def additions(rows, tape, size, states, base):
    """Upper bound with all payers mandatory and each virtual order optional."""
    accepted = [r for r in rows if states[r["event"]] in ("virtual", "funded")]
    mandatory = {k for k, v in states.items() if v == "funded"}
    blocks = [ceiling.enumerate_block(b, tape, all_entries=True, mandatory=mandatory)
              for b in ceiling.components(accepted)]
    assert isclose(m.c.CAPITAL*prod(t["factors"][0] for t in blocks), base["end"], rel_tol=1e-10)
    maximum = m.c.CAPITAL*prod(t["terminal"] for t in blocks)
    veto = {k for b in blocks for k in b["veto_permissions"]}
    gate = {r["event"]: r["event"] not in veto for r in rows}
    nav, nominal, fills, status = ceiling.run(rows, tape, size, gate, all_entries=True)
    assert all(status[k] == v or (v == "virtual" and status[k] == "funded") for k, v in states.items())
    witness = m.metrics(rows, nav, nominal, fills, status, 2, 7)
    assert isclose(witness["end"], maximum, rel_tol=1e-10)
    return dict(hindsight_only=True, upper=maximum, witness=witness, blocks=blocks)


def compare(folder, rows, tape, grid, ref, bars, adverse=False):
    extra = sponsors(rows)
    for cut in (len(grid)//2, *[r["i"] for r in rows if r["event"] in extra]):
        assert sponsors(rows, through=cut) == {r["event"]: extra[r["event"]] for r in rows
                                              if r["i"] <= cut and r["event"] in extra}
    groups = {}
    index = {r["event"]: r for r in rows}
    curves = []
    for method, confirmations in (("base", {}), ("peer", extra)):
        plan = payment(rows, confirmations)
        nav, nominal, orders, states = ceiling.run(plan, tape, len(grid))
        assert "budget" not in states.values()
        account = m.metrics(plan, nav, nominal, orders, states, 2, 7)
        assert not account["insolvent"]
        if not adverse:
            account["checks"] = m.audit(plan, tape, grid, "2x7", orders, folder/"risk", folder/"seat", "4/8")
            if bars is not None:
                account["intrabar"] = m.intrabar(nav, orders, index, bars)
                assert account["intrabar"]["wick_dd"] >= account["max_dd"]-1e-9
        account["orders"] = [dict(o, net=o["risk"]*index[o["event"]]["pnl"]["net"]) for o in orders]
        if method == "base":
            baseline = states
            if not adverse:
                cover.check_original(account, ref, ref["orders"])
            else:
                for k, v in ref["stress"].items():
                    assert isclose(account[k], v, rel_tol=1e-10)
        groups[method] = account
        curves.append(nav)
    assert all(states[k] == ("funded" if k in extra else v) for k, v in baseline.items())
    assert all(baseline[k] == "virtual" and baseline[v] == "funded" for k, v in extra.items())
    for k, peer in extra.items():
        prev, cur = index[peer], index[k]
        assert prev["i"] < cur["i"] < prev["last"] and prev["side"] == cur["side"]
    new = [t for t in account["orders"] if t["event"] in extra]
    assert len(new) == len(extra)
    groups.update(confirmed=extra, net_added=fsum(t["net"] for t in new),
                  wins_added=sum(t["net"] > 0 for t in new))
    if not adverse:
        groups["bound"] = additions(rows, tape, len(grid), baseline, groups["base"])
        assert account["end"] <= groups["bound"]["upper"]+1e-7
    return groups, curves


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt
    ref = m.p.archive(ceiling.REFERENCE, ceiling.DIGEST)
    result = dict(runtime=[sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__],
                  periods={})
    assert result["runtime"] == ref["runtime"]
    for name in m.EARLIER + m.LATER:
        data = json.loads(gzip.decompress((folder/f"{name}.gz").read_bytes()))
        with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as file:
            bars = dict(file)
        group = result["periods"][name] = {}
        curves, accounts = [], []
        with np.load(folder/f"{name}.npz", allow_pickle=False) as file:
            grid = file["grid"]
            for label in cover.CLOCKS:
                previous = ref["periods"][name][label][ceiling.LOCKED]["base"]
                item, balances = compare(folder, data[label], file[label], grid, previous,
                                         bars if label == "all" else None)
                key = label+"_adverse"
                stress = compare(folder, data[key], file[key], grid, previous, None, True)[0] if key in data else item
                item["stress"] = {k: stress["peer"][k] for k in ("end", "max_dd", "trades")}
                item["evidence"] = [{k: r[k] for k in ("event", "i", "last", "sign", "side", "symbol", "model")}
                                    for r in data[label]]
                group[label] = item
                curves.extend(balances)
                accounts.extend((item["base"], item["peer"]))
        returns = pd.DataFrame(np.array(curves).T).vbt.to_returns().vbt.returns(freq="5min")
        np.testing.assert_allclose(returns.total()+1, [r["end"]/m.c.CAPITAL for r in accounts], rtol=1e-10)
        np.testing.assert_allclose(-returns.max_drawdown(), [r["max_dd"] for r in accounts], atol=1e-9)
        g = group["all"]
        print(name, len(g["confirmed"]), round(g["peer"]["end"], 2),
              round(g["peer"]["max_dd"]*100, 2), round(g["bound"]["upper"], 2), flush=True)
    (folder/"result.gz").write_bytes(m.c.pack(result))


def main(root):
    target = root/"okx26-mac-v6-peer-payer.json.gz"
    if target.exists():
        raise FileExistsError(target)
    ref = m.p.archive(ceiling.REFERENCE, ceiling.DIGEST)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    labels = m.p.archive(m.frozen.extra.frozen.SOURCE, m.frozen.extra.frozen.SHA)
    fixed = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    scan = m.p.archive(cover.verify.FILE, cover.verify.DIGEST)
    assert scan["locked"] == ceiling.LOCKED == m.pick({n: scan["periods"][n] for n in m.EARLIER})
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == ref[k] for k in ("risk", "versions", "costs"))
    assert {k: tuple(v) for k, v in ref["windows"].items()} == m.chain.WINDOWS
    for path in map(Path, [m.__file__, cover.__file__, m.src.__file__, m.c.__file__, m.RULE]):
        assert ref["sources"][path.name] == m.o.sha(path)
    sources = {**ref["sources"], **{v.name: m.o.sha(v) for v in map(Path, [__file__, ceiling.__file__])}}
    result.update(locked=ceiling.LOCKED, windows=m.chain.WINDOWS, sources=sources, counts=ref["counts"],
                  inputs=[*ref["inputs"], ceiling.DIGEST], stress_bars=ref["stress_bars"])
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        obs, seat = m.rule.clock.build(folder), m.policy.shadow.seat.build(folder)
        m.swift(folder)
        for name in m.EARLIER + m.LATER:
            inputs = start(name)
            raw, _, broad, market, grid = inputs
            assert m.ranges(inputs, folder, name) == ref["stress_bars"][name]
            book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
            proof = labels["periods"][name]["proof"]
            _, _, groups, paid = m.rule.replay(book, proof, closed, market, grid, obs, seat)
            counts = dict(sources=len(proof), ranked=len(groups["all"]), eligible=len(paid))
            assert counts == ref["counts"][name]
            alt = {m.chain.cap.key(t): t for t in book["alternative"]}
            data, tapes = {}, dict(grid=grid)
            for label, items in groups.items():
                adverse = m.chain.cap.downside(items, alt)
                for kind, group in [(label, items), (label+"_adverse", adverse)]:
                    if kind != label and all(x is y for x, y in zip(group, items, strict=True)):
                        continue
                    table = {t["event"]: t for t in group}
                    rows, tapes[kind] = m.src.pack_rows(group, table.keys(), market, grid)
                    for r in rows:
                        k = r["event"]
                        rate, t = proof[k]["rate"], table[k]
                        sign = int(np.sign((rate or 0.)*t["side"]))
                        assert (sign > 0) == (k in paid)
                        r.update(sign=sign, side=t["side"], release=[leg["j"] for leg in t["legs"]])
                    data[kind] = rows
            (folder/f"{name}.gz").write_bytes(m.c.pack(data))
            np.savez(folder/f"{name}.npz", **tapes)
            print("verified", name, flush=True)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"result.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

"""Bound the value of releasing only virtual seats on a full-book payer conflict.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_virtual_ceiling <directory>
Use original native signed marks. Retain every distinct funded sequence up to
common flat boundaries. All optimal evictions are hindsight diagnostics.
"""
from math import isclose, prod
from pathlib import Path
import sys

from . import mac_v6_virtual_priority as priority

m, cover, ceiling = priority.m, priority.cover, priority.ceiling
REFERENCE = m.p.ROOT/"exp-spike-mac-v6-virtual-priority-okx26-20261220-v1"/"okx26-mac-v6-virtual-priority.json.gz"
DIGEST = "a4929fff79ab8edacb7c1857b7feb29446a1160cbe276123a2c82f77d074f395"


def sections(rows):
    """Merge only identical occupants and funded histories. Keep one set of release choices."""
    initial = {((), ()): ()}
    states, first = initial, 0
    for j, row in enumerate(rows):
        states = {(tuple(h for h in occupied if rows[h]["last"] > row["i"]), funded): actions
                  for (occupied, funded), actions in states.items()}
        if j and all(not occupied for occupied, _ in states):
            yield first, j, {funded: acts for (_, funded), acts in states.items()}
            states, first = initial, j
        future = {}
        for (occupied, funded), actions in states.items():
            if any(rows[h]["symbol"] == row["symbol"] for h in occupied):
                future[occupied, funded] = actions
            elif len(occupied) < 2:
                paid = funded+(j,) if row["payer"] else funded
                future[occupied+(j,), paid] = actions
            else:
                future[occupied, funded] = actions
                if row["payer"]:
                    for h in occupied:
                        if not rows[h]["payer"]:
                            retained = tuple(x for x in occupied if x != h)
                            future[retained+(j,), funded+(j,)] = actions+((row["event"], rows[h]["event"]),)
        states = future
    if rows:
        yield first, len(rows), {funded: acts for (_, funded), acts in states.items()}


def replay(events, actions):
    """Validate a witness independently using chronological notifications, with no future exit time."""
    chosen, seen, held, paid = dict(actions), set(), {}, []
    assert len(chosen) == len(actions)
    for e in events:
        key, sym = e["event"], e["symbol"]
        if not e["kind"]:
            if sym in held and held[sym][0] == key:
                del held[sym]
            continue
        if key in chosen:
            assert len(held) == 2 and sym not in held and e["payer"]
            victims = [s for s, (k, real) in held.items() if k == chosen[key] and not real]
            assert len(victims) == 1, "Only an active virtual reservation can be removed"
            del held[victims[0]]
            seen.add(key)
        if sym not in held and len(held) < 2:
            held[sym] = (key, e["payer"])
            if e["payer"]:
                paid.append(key)
    assert not held and seen == chosen.keys()
    return paid


def local_factor(rows, tape, path):
    if not path:
        return 1.
    left = rows[path[0]]["i"]
    selected = [dict(rows[j], i=rows[j]["i"]-left, last=rows[j]["last"]-left) for j in path]
    size = max(r["last"] for r in selected)+1
    nav, _, fills, states = ceiling.run(selected, tape, size)
    assert len(fills) == len(selected) and set(states.values()) == {"funded"}
    assert nav.min() > 0 and min(t["risk"] for t in fills)*.5*(1-m.src.MAX_DD) > m.src.EPS
    return float(nav[-1]/m.c.CAPITAL)


def solve(rows, tape, size, ref):
    """Check original and score policies are feasible before taking each local maximum."""
    events = priority.stream(rows)
    assert events == ref["events"]
    position = {row["event"]: i for i, row in enumerate(rows)}
    assert len(position) == len(rows)
    check = {k: [position[v["event"]] for v in ref[k]["orders"]] for k in ("base", "priority")}
    assert replay(events, ()) == [v["event"] for v in ref["base"]["orders"]]
    actual = [(v["event"], v["evicted"]) for v in ref["decisions"] if v["evicted"]]
    assert replay(events, actual) == [v["event"] for v in ref["priority"]["orders"]]
    parts, witness, actions = [], [], []
    for first, end, paths in sections(rows):
        ids = list(paths)
        factors = [local_factor(rows, tape, path) for path in ids]
        best = max(range(len(ids)), key=factors.__getitem__)
        for k in check:
            assert tuple(j for j in check[k] if first <= j < end) in paths
        checks = {k: ids.index(tuple(j for j in check[k] if first <= j < end)) for k in check}
        parts.append(dict(first=first, end=end, paths=ids, factors=factors, best=best, checks=checks))
        witness.extend(rows[j] for j in ids[best])
        actions.extend(paths[ids[best]])
    for k in check:
        rebuilt = m.c.CAPITAL*prod(t["factors"][t["checks"][k]] for t in parts)
        assert isclose(rebuilt, ref[k]["end"], rel_tol=1e-10)
    paid = replay(events, actions)
    assert [v["event"] for v in witness] == paid
    nav, nominal, fills, states = ceiling.run(witness, tape, size)
    assert [v["event"] for v in fills] == paid
    metrics = m.metrics(witness, nav, nominal, fills, states, 2, 7)
    maximum = m.c.CAPITAL*prod(t["factors"][t["best"]] for t in parts)
    assert isclose(metrics["end"], maximum, rel_tol=1e-10)
    assert maximum >= max(ref[k]["end"] for k in check)-1e-7
    return dict(upper=maximum, witness=metrics, actions=actions, sections=parts,
                events=[v["event"] for v in rows], alternatives=sum(len(t["paths"]) for t in parts))


def main(root):
    target = root/"okx26-mac-v6-virtual-ceiling.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(REFERENCE, DIGEST)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert old["locked"] == ceiling.LOCKED and all(result[k] == old[k] for k in ("risk", "versions", "costs"))
    assert {k: tuple(v) for k, v in old["windows"].items()} == m.chain.WINDOWS
    for path in map(Path, [priority.__file__, m.__file__, ceiling.__file__, m.src.__file__, m.c.__file__]):
        assert old["sources"][path.name] == m.o.sha(path)
    result.update(locked=ceiling.LOCKED, windows=old["windows"], counts=old["counts"],
                  sources={**old["sources"], Path(__file__).name: m.o.sha(Path(__file__))},
                  inputs=[*old["inputs"], DIGEST], hindsight_only=True, periods={})
    for name in m.EARLIER + m.LATER:
        raw, _, broad, market, grid = start(name)
        book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
        alternative = {m.chain.cap.key(t): t for t in book["alternative"]}
        output = result["periods"][name] = {}
        for label, items in m.chain.cc.groups(book["tickets"]):
            ref = old["periods"][name][label]
            quotes = {t["event"]: t["payer"] for t in ref["events"] if t["kind"]}
            subset = [t for t in items if t["event"] in quotes]
            adverse = m.chain.cap.downside(subset, alternative)
            assert all(a is b for a, b in zip(subset, adverse, strict=True))
            rows, tape = m.src.pack_rows(subset, {k for k, v in quotes.items() if v}, market, grid)
            output[label] = solve(rows, tape, len(grid), ref)
        print(name, [round(r["upper"], 2) for r in output.values()], flush=True)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

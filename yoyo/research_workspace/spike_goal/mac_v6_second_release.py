"""Bound every second-request policy including immediate release of a refused seat.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_second_release <directory>
This is a retrospective impossibility check. All witnesses use future
information. Reuse native signed receipts, sizing and the original clocks.
"""
import gzip
import json
from math import isclose, prod
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_peer_lead as lead
from . import mac_v6_second_frontier as prior

m, h, week = lead.m, lead.history, prior.week
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_second_release"
VOLUME = m.p.ROOT/"exp-spike-mac-v6-second-volume-okx26-20261220-v1"/"okx26-mac-v6-second-volume.json.gz"
VOL_SHA = "663793997ab5fffec033a549eed5cb47d64871ca8c7550b138a069b4f233749a"


def requests(rows, actual, reserved, skipped):
    """Independently check every veto and omission against pre-admission seats."""
    seats = {}
    for j, r in enumerate(rows):
        i, s, key = r["i"], r["symbol"], r["event"]
        seats = {k: t for k, t in seats.items() if t[0] > i}
        second = s not in seats and len(seats) == 1 and r["payer"] and next(iter(seats.values()))[1]
        if j in skipped:
            assert second and j not in reserved and key not in actual
            continue
        status = actual[key]
        if j in reserved:
            assert second and status == "virtual"
        elif second:
            assert status in ("funded", "budget")
            yield j
        if s in seats:
            assert status == "symbol"
        elif len(seats) == 2:
            assert status == "capacity"
        elif status == "budget":
            assert r["payer"]
        else:
            assert status == ("funded" if r["payer"] and j not in reserved else "virtual")
            seats[s] = (r["last"], status == "funded")


def expand(block, tape, scale, fraction, lower):
    """Each new branch fixes one later decision in the realized request stream."""
    offset = block[0]["i"]-1
    rows = [dict(t, i=t["i"]-offset, last=t["last"]-offset) for t in block]
    size = max(t["last"] for t in rows)+1
    pending, options = [((), (), -1)], []
    assert 0 < lower <= 1
    while pending:
        reserve, skip, after = pending.pop()
        present = [t for j, t in enumerate(rows) if j not in skip]
        gate = {t["event"]: j not in reserve for j, t in enumerate(rows)}
        checks = []
        nav, _, orders, states = m.weights(present, tape, size, 2, scale, checks, fraction, second_eligible=gate)
        assert nav.min() > 0 and len(states) == len(present)
        for message, risk in checks:
            if risk:
                assert .5*risk*lower > m.src.EPS
            else:
                basis = scale*message["equity"]
                assert m.src.BUDGET*basis < message["reserved"] or 3*basis < message["nominal"]
        for j in requests(rows, states, reserve, skip):
            if j > after:
                pending.extend([(reserve+(j,), skip, j), (reserve, skip+(j,), j)])
        options.append(dict(prior.profile(nav), veto=reserve, skip=skip, funded=len(orders),
                            budget=sum(s == "budget" for s in states.values())))
    return options


def safest(blocks):
    """Minimize worst drawdown, independent of terminal amount, with a carried peak."""
    frontier = [(0., 1., ())]
    widths = []
    for block in blocks:
        candidates = []
        for dd, ratio, route in frontier:
            for j, option in enumerate(block["choices"]):
                worst = max(dd, option["dd"], 1-ratio*option["low"])
                ending = min(ratio*option["end"], option["end"]/option["high"])
                candidates.append((worst, ending, route+(j,)))
        frontier = []
        for v in sorted(candidates, key=lambda t: (t[0], -t[1], t[2])):
            if not frontier or v[1] > frontier[-1][1]:
                frontier.append(v)
        widths.append(len(frontier))
    return frontier[0], widths


def reduce_path(rows, blocks, route):
    """Map the chosen path back to original quotes with skipped seconds physically absent."""
    quotes, translated, omitted = [], [], []
    assert len(blocks) == len(route)
    for b, index in zip(blocks, route):
        part = rows[b["left"]:b["right"]]
        choice = b["choices"][index]
        keep = [i for i in range(len(part)) if i not in choice["skip"]]
        assert keep[0] == 0
        left = len(quotes)
        quotes.extend(part[i] for i in keep)
        omitted.extend(part[i]["event"] for i in choice["skip"])
        local = dict(choice, veto=[keep.index(v) for v in choice["veto"]])
        translated.append(dict(left=left, right=len(quotes), choices=[local]))
    return quotes, translated, omitted


def check_fixed(blocks, old):
    """The subset without a release must match every previous reserve-only branch."""
    restricted = []
    for pos, b in enumerate(blocks):
        subset = [v for v in b["choices"] if not v["skip"]]
        restricted.append(dict(b, choices=subset))
        if old is None:
            continue
        previous = old["blocks"][pos]
        assert (previous["left"], previous["right"]) == (b["left"], b["right"])
        assert len(previous["choices"]) == len(subset)
        for v, ref in zip(subset, previous["choices"]):
            assert v["veto"] == tuple(ref["veto"])
            assert all(v[k] == ref[k] for k in ("budget", "funded"))
            assert all(isclose(v[k], ref[k], abs_tol=1.e-10) for k in ("end", "high", "low", "dd"))
    best, _ = prior.join(restricted)
    if old is not None:
        assert len(blocks) == len(old["blocks"]) and (best is None) == (old["bounded"] is None)
        if best:
            assert isclose(best[0], old["bounded"]["end"], rel_tol=1.e-9)
    return best, sum(len(b["choices"]) for b in restricted)


def solve(folder, rows, tape, grid, bars, key, original, old, causal):
    fraction, cfg = key.split("@")
    scale = int(cfg.split("x")[1])
    # No path that could improve the minimum DD or satisfy the gate starts
    # any block lower than this fraction of the original capital.
    lower = 1-max(prior.LIMIT, original["max_dd"])
    blocks = [dict(left=a, right=b, choices=expand(rows[a:b], tape, scale, fraction, lower))
              for a, b in prior.split(rows)]
    bounded, widths = prior.join(blocks)
    safest_path, minimax_widths = safest(blocks)
    fixed, count = check_fixed(blocks, old)
    assert (safest_path[0] < prior.LIMIT) == (bounded is not None)
    assert fixed is None or (bounded and bounded[0]+1.e-7 >= fixed[0])
    assert safest_path[0] <= min(causal["max_dd"], original["max_dd"])+1.e-9
    for r in (original, causal):
        assert r["max_dd"] >= prior.LIMIT or (bounded and bounded[0]+1.e-7 >= r["end"])
    out = dict(blocks=blocks, widths=widths, minimax_widths=minimax_widths, reserve_samples=count,
               reserve_end=None if fixed is None else fixed[0], bounded=None,
               samples=sum(len(b["choices"]) for b in blocks), paths=prod(len(b["choices"]) for b in blocks))
    legs = {t["event"]: t for t in rows}
    routes = dict(base=(0,)*len(blocks), safest=safest_path[2])
    if bounded:
        routes["bounded"] = bounded[2]
    replayed = {}
    for label, route in routes.items():
        if route not in replayed:
            kept, local, skipped = reduce_path(rows, blocks, route)
            r, nav = prior.replay(folder, key, kept, tape, grid, legs, bars, local, (0,)*len(blocks), audit=True)
            r.update(skipped=skipped, route=route)
            replayed[route] = r, nav
        out[label] = replayed[route][0]
    week.check_full(out["base"], original, original["orders"])
    assert isclose(out["safest"]["max_dd"], safest_path[0], abs_tol=1.e-9)
    if bounded:
        assert isclose(out["bounded"]["end"], bounded[0], rel_tol=1.e-9)
        assert out["bounded"]["max_dd"] < prior.LIMIT
    return out, list(replayed.values())


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    early = m.p.archive(h.SOURCE, h.SHA)
    old = m.p.archive(prior.SECOND_FILE, prior.SECOND_SHA)
    recent = m.p.archive(VOLUME, VOL_SHA)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == early["runtime"] == old["runtime"] == recent["runtime"]
    periods = {}
    for n in h.NAMES:
        batches = json.loads(gzip.decompress((folder/f"{n}.gz").read_bytes()))
        periods[n] = {}
        with np.load(folder/f"{n}-stress.npz", allow_pickle=False) as data:
            bars = dict(data)
        with np.load(folder/f"{n}.npz", allow_pickle=False) as tapes:
            for label, rows in batches.items():
                refs = None if n == h.prior.NAME else old["periods"][n][label]["accounts"]
                accounts, checked = {}, []
                for key in [old["locked"], *old["hindsight"]]:
                    prev = refs[key] if refs else None
                    original = prev["base"] if prev else early["accounts"][label][key]
                    ref = recent["periods"][n][label].get(key, original)
                    accounts[key], paths = solve(folder, rows, tapes[label], tapes["grid"], bars,
                                                 key, original, prev, ref)
                    checked.extend(paths)
                frame = pd.DataFrame({i: x[1] for i, x in enumerate(checked)})
                returns = frame.vbt.to_returns().vbt.returns(freq="5min")
                np.testing.assert_allclose(returns.total()+1, [v[0]["end"]/prior.CAP for v in checked], rtol=1.e-9)
                np.testing.assert_allclose(-returns.max_drawdown(), [v[0]["max_dd"] for v in checked], atol=1.e-9)
                periods[n][label] = dict(accounts=accounts, checked=len(checked),
                                         swift=sum(v[0]["audit"]["swift"] for v in checked))
                print(n, label, len(checked), sum(x["samples"] for x in accounts.values()), flush=True)
    (folder/"output.gz").write_bytes(m.c.pack(dict(periods=periods, runtime=runtime)))


def main(root):
    target = root/"okx26-mac-v6-second-release.json.gz"
    if target.exists():
        raise FileExistsError(target)
    reference = m.frozen.extra.frozen
    pairs = [(h.SOURCE, h.SHA), (prior.SECOND_FILE, prior.SECOND_SHA), (VOLUME, VOL_SHA),
             (reference.SOURCE, reference.SHA), (m.policy.weeks.SOURCE, m.policy.weeks.SHA),
             (m.rule.clock.SOURCE, m.rule.clock.SHA)]
    first, old, causal, base, daily, fixed = [m.p.archive(*pair) for pair in pairs]
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(src[k] == result[k] for k in ("versions", "risk", "costs")
               for src in (first, old, causal, base, daily, fixed))
    assert first["locked"] == old["locked"] == causal["locked"]
    assert first["hindsight"] == old["hindsight"] and old["max_dd"] == prior.LIMIT
    assert causal["windows"] == {**first["windows"], **old["windows"]}
    assert causal["stress_bars"] == {h.prior.NAME: first["stress_bars"], **old["stress_bars"]}
    assert causal["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(causal["sources"])
    for p in map(Path, (__file__, lead.__file__, m.__file__, m.src.__file__, m.c.__file__, prior.__file__,
                        week.__file__, m.RULE, m.rule.clock.__file__, m.rule.clock.RULE, m.policy.shadow.__file__,
                        prior.cover.__file__, h.__file__, h.prior.source.__file__)):
        assert sources.setdefault(p.name, m.o.sha(p)) == m.o.sha(p)
    result.update({k: causal[k] for k in ("windows", "locked", "stress_bars", "swift_version")})
    result.update(hindsight=old["hindsight"], hindsight_only=True, target=m.TARGET, max_dd=prior.LIMIT,
                  sources=sources, inputs=list(dict.fromkeys([*causal["inputs"], *(s for _, s in pairs)])),
                  counts={})
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        obs = m.rule.clock.build(folder)
        for n in h.NAMES:
            if n == h.prior.NAME:
                _, (book, market, grid, original, _) = h.prior.source.earlier()
                proof = original["proof"]
                assert proof == first["proof"]
            else:
                raw, _, broad, market, grid = start(n)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
                proof = base["periods"][n]["proof"]
            assert [grid[288], grid[-1]] == result["windows"][n]
            counts = lead.prepare(folder, n, book, proof, market, grid, closed, obs, result["stress_bars"][n])
            assert counts["allowed"] == len(causal["selection"][n]["entries"]["all"])
            result["counts"][n] = counts
            print(n, counts, flush=True)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

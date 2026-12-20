"""Check local volume at a second funded Mac quote without touching native fills.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_second_volume <directory>
Use original delayed quotes and signed native legs. Closed volume is an ordinal
observation on a single contract, not a conversion to underlying capacity.
"""
from collections import defaultdict
import gzip
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_volume_floor as floor
from . import mac_v6_peer_lead as lead

m, h, panel, week = floor.m, floor.h, floor.panel, lead.week
RULE = m.RULE.with_name("MacSecondVolume.swift")
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_second_volume"


def observe(stamps, grid, i):
    """Only candles.v at the two adjacent M5 closes i-1 and i, ending at the current quote."""
    if not 2 <= i == len(grid)-1:
        raise ValueError("Require a prefix ending at the quote")
    pair = [stamps[str(j)] for j in (i-1, i)]
    for bar, j in zip(pair, (i-1, i)):
        if (bar["start"] != grid[j-1] or grid[j]-grid[j-1] != m.o.FIVE or
                not isfinite(bar["vol"]) or bar["vol"] < 0):
            raise ValueError("Misaligned or invalid reported volume")
    return [b["vol"] for b in pair]


def decide(events, observations, refused=frozenset()):
    """At an admission the only seat information needed is the prior release stream."""
    seats, decisions = {}, []
    for e in events:
        k, s, i = e["event"], e["symbol"], e["time"]
        if not e["kind"]:
            if s in seats and seats[s][0] == k:
                del seats[s]
            continue
        peer = None
        if s in seats:
            status = "symbol"
        elif len(seats) == 2:
            status = "capacity"
        elif not e["payer"]:
            status = "virtual"
        else:
            peer = next((a for a, paid in seats.values() if paid), None)
            if peer is not None and observations[k][1] <= observations[k][0]:
                status = "filtered"
            else:
                status = "budget" if k in refused else "funded"
        if status in ("funded", "virtual"):
            seats[s] = (k, e["payer"])
        decisions.append(dict(event=k, i=i, peer=peer, status=status))
    return decisions


def verify(events, observations, decisions, exe):
    """Clip before any later quote, release, observation or refusal, and replay Swift independently."""
    refused = {d["event"] for d in decisions if d["status"] == "budget"}
    cuts = sorted({d["i"] for d in decisions if d["peer"] is not None})
    for cut in cuts:
        past = [e for e in events if e["time"] <= cut]
        seen = {e["event"]: observations[e["event"]] for e in past if e["kind"]}
        assert decide(past, seen, refused & seen.keys()) == [d for d in decisions if d["i"] <= cut]
    messages = [dict(event=e["event"], symbol=e["symbol"], bid=bool(e["kind"]), paid=e["payer"],
                     refused=e["event"] in refused, volume=observations[e["event"]] if e["kind"] else [])
                for e in events]
    reply = json.loads(subprocess.check_output([exe], input=json.dumps(messages, allow_nan=False).encode()))
    assert reply == [[d["status"], d["peer"] or ""] for d in decisions]
    return cuts


def route(rows, events, observations, tape, grid, bars, key):
    """Replay only the first new budget rejection, never assume a later refusal still holds."""
    fraction, config = key.split("@")
    scale = int(config.split("x")[1])
    refused = set()
    while True:
        decisions = decide(events, observations, refused)
        expected = {d["event"]: d["status"] for d in decisions if d["status"] != "filtered"}
        kept = [r for r in rows if r["event"] in expected]
        nav, nominal, orders, actual = m.weights(kept, tape, len(grid), 2, scale, variant=fraction)
        if actual == expected:
            break
        k = next(k for k in expected if actual.get(k) != expected[k])
        assert k not in refused and actual[k] == "budget" and expected[k] == "funded"
        refused.add(k)
    account = m.metrics(kept, nav, nominal, orders, actual, 2, scale)
    assert not account["insolvent"]
    by_key = {r["event"]: r for r in kept}
    account["orders"] = [dict(o, net=o["risk"]*by_key[o["event"]]["pnl"]["net"]) for o in orders]
    account["intrabar"] = m.intrabar(nav, orders, by_key, bars)
    assert account["intrabar"]["wick_dd"] >= account["max_dd"]-1.e-9
    return decisions, kept, nav, orders, account


def evaluate(folder):
    import pandas as pd
    import vectorbt as vbt

    cache = m.p.archive(panel.SOURCE, panel.SHA)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == cache["runtime"]
    first = m.p.archive(h.SOURCE, h.SHA)
    other = m.p.archive(lead.shared.pair.SOURCE, lead.shared.pair.SHA)
    periods = {}
    for n in h.NAMES:
        batches = json.loads(gzip.decompress((folder/f"{n}.gz").read_bytes()))
        periods[n] = {}
        with np.load(folder/f"{n}-stress.npz", allow_pickle=False) as data:
            bars = dict(data)
        with np.load(folder/f"{n}.npz", allow_pickle=False) as tapes:
            grid = tapes["grid"]
            for label, rows in batches.items():
                out = periods[n][label] = {}
                before = cache["periods"][n][label]["accounts"]
                legs = {r["event"]: r for r in rows}
                events = week.prior.stream(rows)
                assert [e["event"] for e in events if e["kind"]] == list(legs)
                obs = {k: r["pair"] for k, r in legs.items()}
                curves, tape = {}, tapes[label]
                for key in cache["keys"]:
                    fraction, config = key.split("@")
                    base_nav, _, base = week.account(rows, tape, grid, key, legs, bars)
                    ref = (first["accounts"][label][key] if n == h.prior.NAME else
                           other["periods"][n][label][key]["base"])
                    assert before[key]["base"] == {k: ref[k] for k in before[key]["base"]}
                    week.check_full(base, ref, ref["orders"])
                    decisions, kept, nav, orders, r = route(rows, events, obs, tape, grid, bars, key)
                    r["cuts"] = verify(events, obs, decisions, folder/"volume")
                    r["audit"] = m.audit(kept, tape, grid, config, orders, folder/"risk", folder/"seat", fraction)
                    omitted = {d["event"] for d in decisions if d["status"] == "filtered"}
                    r.update(influence=week.influence(base, r, omitted), decisions=decisions,
                             passed=week.qualified(r), stress_passed=week.qualified(r, stress=True),
                             base={k: base[k] for k in ("end", "max_dd", "trades", "win", "components")})
                    out[key] = r
                    curves[key], curves[key+"/base"] = nav, base_nav
                ret = pd.DataFrame(curves).vbt.to_returns().vbt.returns(freq="5min")
                stats = [out[k[:-5]]["base"] if k.endswith("/base") else out[k] for k in curves]
                np.testing.assert_allclose(ret.total()+1, [v["end"]/m.c.CAPITAL for v in stats], atol=1.e-9, rtol=1.e-9)
                np.testing.assert_allclose(-ret.max_drawdown(), [v["max_dd"] for v in stats], atol=1.e-8, rtol=0.)
        print(n, [round(r["end"], 2) for r in periods[n]["all"].values()], flush=True)
    (folder/"output.gz").write_bytes(m.c.pack(dict(runtime=runtime, periods=periods)))


def prepare(folder, n, book, market, grid, cache):
    """Recover all original tickets, including those rejected by previous entry studies."""
    clocks = cache["selection"][n]["clocks"]
    selected = m.rule.source.pc.subset(book, set(clocks["all"]["proof"]))
    assert np.all(np.diff(grid) == m.o.FIVE)
    assert m.ranges((None, None, None, market, grid), folder, n) == cache["stress_bars"][n]
    groups = dict(m.chain.cc.groups(selected["tickets"]))
    h.prior.early.paired(groups)
    alt = {m.chain.cap.key(t): t for t in selected["alternative"]}
    required, batches, entries, arrays = defaultdict(set), {}, {}, dict(grid=grid)
    for label, items in groups.items():
        prior = clocks[label]
        paid = set(prior["paid"])
        adverse = m.chain.cap.downside(items, alt)
        assert len(items) == len(adverse) and all(a is b for a, b in zip(items, adverse))
        index = {t["event"]: t for t in items}
        assert len(index) == len(items) and index.keys() == prior["proof"].keys() and paid <= index.keys()
        rows, arrays[label] = m.src.pack_rows(items, paid, market, grid)
        batches[label], entries[label] = rows, {}
        for row in rows:
            k, i, s = row["event"], row["i"], row["symbol"]
            t = index[k]
            assert t["time"] == prior["proof"][k]["time"] == grid[i]
            assert t["price"] == market[s][0][i] and i >= 2
            row.update(side=t["side"], release=[v["j"] for v in t["legs"]])
            required[s].update((i-1, i))
            entries[label][k] = dict(symbol=s, i=i, time=t["time"], payer=row["payer"], model=t["model"])
    frames = floor.gap.read_ranges(market, grid, cache["stress_bars"][n])
    bars = floor.raw_bars(frames, grid, required)
    for label, rows in batches.items():
        for r in rows:
            i = r["i"]
            pair = observe(bars[r["symbol"]], grid[:i+1], i)
            r["pair"] = entries[label][r["event"]]["pair"] = pair
    (folder/f"{n}.gz").write_bytes(m.c.pack(batches))
    np.savez(folder/f"{n}.npz", **arrays)
    return dict(prices=bars, entries=entries, volume_sha=sha256(m.c.pack(bars)).hexdigest())


def build(folder):
    exe = folder/"volume"
    subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", exe], check=True)
    return exe


def main(root):
    target = root/"okx26-mac-v6-second-volume.json.gz"
    if target.exists():
        raise FileExistsError(target)
    cache = m.p.archive(panel.SOURCE, panel.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == cache[k] for k in ("risk", "costs", "versions"))
    assert tuple(cache["keys"]) == lead.cover.KEYS and cache["locked"] == lead.cover.KEYS[1]
    assert cache["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(cache["sources"])
    files = (__file__, RULE, m.__file__, m.RULE, m.src.__file__, m.c.__file__, week.__file__,
             week.prior.__file__, panel.__file__, floor.__file__, floor.gap.__file__, h.__file__,
             lead.__file__, lead.shared.__file__, h.prior.source.__file__, m.o.ROOT/"yoyo/monitor/full_history_store.py")
    for p in map(Path, files):
        assert sources.setdefault(p.name, m.o.sha(p)) == m.o.sha(p)
    result.update({k: cache[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=list(dict.fromkeys([*cache["inputs"], panel.SHA, h.SHA, lead.shared.pair.SHA,
                                             m.policy.weeks.SHA])), sources=sources, selection={})
    seen = {}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        build(folder)
        for n in h.NAMES:
            if n == h.prior.NAME:
                _, (book, market, grid, _, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(n)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
            assert [grid[288], grid[-1]] == result["windows"][n]
            data = result["selection"][n] = prepare(folder, n, book, market, grid, cache)
            for symbol, table in data["prices"].items():
                for v in table.values():
                    assert seen.setdefault((symbol, v["start"]), v) == v
            print(n, len(data["entries"]["all"]), len(seen), flush=True)
        result["unique_bars"] = len(seen)
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    if sys.argv[1] == "--vectorbt":
        evaluate(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]))

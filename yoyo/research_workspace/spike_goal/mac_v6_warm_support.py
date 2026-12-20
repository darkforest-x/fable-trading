"""Extend only the historical support clock, never the Mac account or its paired draws.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_warm_support <directory>
Additional candles are local OKX public M5 observations before each original
price prefix. A later first record is reported, never padded or forward-filled.
"""
import gzip
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_v6_past_support as past

m, h, shared = past.m, past.h, past.shared
SOURCE = m.p.ROOT/"exp-spike-mac-v6-past-support-okx26-20261220-v1"/"okx26-mac-v6-past-support.json.gz"
SHA = "f71a9c27feb8121bd71013e8876b847854e87cace060ecedaefc8b235fe48abc"


def prepend(symbol, times, prices):
    """Prepend at most 8640 older closes. The first existing M5 opens one step before times[0]."""
    step = m.o.FIVE
    if len(times) != len(prices) or len(times) <= past.WARM or not np.all(np.diff(times) == step):
        raise ValueError("Invalid original grid")
    assert np.isfinite(prices).all() and np.min(prices) > 0
    path = m.o.RUNTIME/"full-history"/(symbol+".sqlite3")
    end = int(times[0])-step
    with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as conn:
        first, = conn.execute("SELECT min(t) FROM candles WHERE period='5m'").fetchone()
        row = conn.execute("SELECT c FROM candles WHERE period='5m' AND t=?", (end,)).fetchone()
    if first is None or first > end or (end-first) % step or row != (prices[0],):
        raise ValueError("Source clock or join mismatch")
    start = max(first, end-past.LOOKBACK*step)
    length = (end-start)//step
    digest = None
    if length:
        frame, digest = m.c.bars(symbol, start+past.WARM*step, end)
        old = frame.index.as_unit("ms").asi8
        assert len(old) == length and old[-1]+step == times[0] and old[0] == start+step
        times = np.r_[old, times]
        prices = np.r_[frame.close.values, prices]
        assert np.all(np.diff(times) == step)
    return times, prices, dict(first=first, start=start, end=end, count=length, sha256=digest)


def reconcile(now, old, length):
    """Existing reference times cannot disappear and a full previous lookback cannot change."""
    assert (now["time"], now["expiry"], now["clock"], now["span"]) == (
        old["time"], old["expiry"], old["clock"], old["span"])
    assert now["i"] == old["i"]+length and now["count"] >= old["count"]
    assert not old["keep"] or now["keep"]
    if not old["cold"]:
        assert now["count"] == old["count"]
    if now["count"] == old["count"]:
        assert now["last"] == [v+length for v in old["last"]]
    return now["keep"] != old["keep"]


def observe(records, before, market, grid, exe):
    groups, infos, clocks = {}, {}, {}
    for s in sorted({r["symbol"] for r in records.values()}):
        first = int(np.flatnonzero(np.isfinite(market[s][0]))[0])
        times, prices, data = prepend(s, grid[first:], market[s][0][first:])
        key = m.c.clock(times, prices)
        original = m.c.clock(grid[first:], market[s][0][first:])
        assert np.array_equal(key[data["count"]+past.WARM:], original[past.WARM:])
        infos[s] = dict(data, offset=first)
        groups[s] = times, prices
        clocks[s] = key
    proof, changed, messages = {}, [], []
    assert records.keys() == before.keys()
    for k in sorted(records, key=lambda j: (records[j]["time"], j)):
        r = records[k]
        s = r["symbol"]
        times, prices = groups[s]
        length = infos[s]["count"]
        index = r["i"]-infos[s]["offset"]+length
        assert r["time"] == times[index]
        choice, msg = past.probe(times[:index+1], prices[:index+1], clocks[s][:index+1], index)
        if reconcile(choice, before[k], length):
            changed.append(k)
        proof[k] = dict(choice, symbol=s, last_times=[int(times[j]) for j in choice["last"]])
        messages.append(msg)
    expected = [q["count"] for q in proof.values()]
    for size in (len(messages)//2, len(messages)):
        raw = json.dumps(messages[:size], allow_nan=False).encode()
        assert json.loads(subprocess.check_output([exe], input=raw)) == expected[:size]
    return dict(proof=proof, history=infos, changed=changed)


def prepare(folder, name, book, grid, market, records, before, old, exe):
    assert m.ranges((None, None, None, market, grid), folder, name) == old["stress_bars"][name]
    result = observe(records, before["proof"], market, grid, exe)
    enabled = {k for k, t in result["proof"].items() if t["keep"]}
    assert len(enabled) == before["kept"]+len(result["changed"])
    paid = {k for k, v in records.items() if v["payer"]}
    missing = sorted(k for k in enabled if not records[k]["controls"])
    selected = m.rule.source.pc.subset(book, set(records))
    groups = dict(m.chain.cc.groups(selected["tickets"]))
    kept = {l: [t for t in group if t["event"] in enabled] for l, group in groups.items()}
    for subset in (groups, kept):
        h.prior.early.paired(subset)
        h.prior.early.paired({l: [t for t in ts if t["event"] in paid] for l, ts in subset.items()})
    alternatives = {m.chain.cap.key(t): t for t in selected["alternative"]}
    packed, arrays = {}, dict(grid=grid)
    for label, items in kept.items():
        assert {t["event"] for t in items} == (enabled if label == "all" else enabled-set(missing))
        adverse = m.chain.cap.downside(items, alternatives)
        assert len(adverse) == len(items) and all(a is b for a, b in zip(items, adverse))
        rows, arrays[label] = m.src.pack_rows(items, paid, market, grid)
        legs = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                 release=[v["j"] for v in t["legs"]]) for t in items}
        packed[label] = dict(rows=rows, legs=legs, original=len(groups[label]), payers=len(paid & legs.keys()))
    (folder/f"{name}.gz").write_bytes(m.c.pack(packed))
    np.savez(folder/f"{name}.npz", **arrays)
    result.update(kept=len(enabled), eligible=len(paid & enabled), missing=missing)
    return result


def overlap(left, right):
    """Compare absolute references for identical source quotes across shifted starts."""
    common = []
    for k in sorted(left.keys() & right.keys()):
        a, b = left[k], right[k]
        if a["time"] != b["time"]:
            continue
        assert all(a[field] == b[field] for field in ("symbol", "expiry", "clock", "count", "keep", "last_times"))
        common.append(k)
    return common


def main(root):
    target = root/"okx26-mac-v6-warm-support.json.gz"
    if target.exists():
        raise FileExistsError(target)
    old = m.p.archive(SOURCE, SHA)
    coverage = m.p.archive(past.SOURCE, past.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == old[k] == coverage[k] for k in ("risk", "costs", "versions"))
    assert old["windows"] == coverage["windows"] and tuple(old["keys"]) == shared.cover.KEYS
    assert old["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(old["sources"])
    for p in map(Path, (__file__, past.__file__, past.RULE, m.__file__, m.c.__file__, m.RULE, m.src.__file__,
                        h.__file__, h.prior.source.__file__, shared.__file__, shared.week.__file__)):
        assert sources.setdefault(p.name, m.o.sha(p)) == m.o.sha(p)
    result.update({k: old[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=[*old["inputs"], SHA], sources=sources, selection={})
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        exe = past.build(folder)
        for n in h.NAMES:
            if n == h.prior.NAME:
                _, (book, market, grid, _, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(n)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
            assert [grid[288], grid[-1]] == result["windows"][n]
            rows = coverage["periods"][n]["records"]
            info = prepare(folder, n, book, grid, market, rows, old["selection"][n], old, exe)
            result["selection"][n] = info
            print(n, len(info["changed"]), info["kept"], len(info["missing"]), flush=True)
        result["common"] = overlap(*(result["selection"][n]["proof"] for n in ("primary", "recent")))
        subprocess.run([m.src.VBT, "-m", shared.MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    assert result["runtime"] == old["runtime"]
    for n, period in result["periods"].items():
        for label, data in period.items():
            for key, value in data["accounts"].items():
                base = old["periods"][n][label]["accounts"][key]
                assert value["base"] == base["base"]
                value["change"] = shared.week.prior.movement(base, value)
                value["cold"] = {k: base[k] for k in ("trades", "end", "max_dd", "win", "components")}
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

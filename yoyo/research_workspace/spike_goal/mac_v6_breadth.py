"""Independent market breadth at native Mac confirmation, using only closed OKX M5 prices.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_breadth <directory>
Reuse signed native orders, cash flows and eligibility. Only the admission mask
changes. The fixed desk list predates the test, not necessarily the observations.
"""
from collections import Counter
import gzip
from hashlib import sha256
import json
from math import fsum, isclose
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

import numpy as np

from .observe import FIVE
from . import mac_v6_btc_direction as btc
from . import peers

RULE = Path(__file__).with_name("radar")/"MacBreadth.swift"
m, h, loss = btc.m, btc.h, btc.loss
REF = peers.ROOT/"exp-spike-mac-v6-btc-direction-okx26-20261220-v1"/"okx26-mac-v6-btc-direction.json.gz"
SHA = "c37560d56a26189d0b039fdae1061c1688a218f25de8121716f9ce9ba0e85ae1"


def inspect(times, prices, quote, symbol, side, payer):
    """One signed vote per non-target instrument across 289 closes ending before the quote."""
    if (side not in (-1, 1) or isinstance(side, bool) or type(payer) is not bool
            or symbol not in prices or np.shape(times) != (289,) or quote % FIVE
            or times[-1]+FIVE != quote or not np.all(np.diff(times) == FIVE)):
        raise ValueError("Expected aligned market prefixes ending at confirmation")
    endpoints, missing = {}, []
    digest = sha256()
    for name in sorted(prices):
        values = np.asarray(prices[name], dtype="<f8")
        if values.shape != (289,) or np.isinf(values).any() or (values <= 0).any():
            raise ValueError("Invalid M5 panel")
        absent = np.isnan(values)
        if np.any(absent[1:] & ~absent[:-1]) or (name == symbol and absent[0]):
            raise ValueError("Missing candidate or discontinuous peer history")
        digest.update(name.encode()+b"\0"+values.tobytes())
        if absent[0]:
            missing.append(name)
        else:
            endpoints[name] = [float(values[0]), float(values[-1])]
    votes = [(b > a)-(b < a) for name, (a, b) in endpoints.items() if name != symbol]
    opposite = bool(side*sum(votes) < 0)
    return dict(start=int(times[0]), signal=int(times[-1]), quote=int(quote), symbol=symbol,
                side=int(side), payer=payer, endpoints=endpoints, missing=missing, digest=digest.hexdigest(),
                up=votes.count(1), down=votes.count(-1), flat=votes.count(0),
                opposite=opposite, drop=payer and opposite)


def panel(desk, grid, market):
    """Include the whole archived list, including peers with no eligible orders in this window."""
    symbols = desk["symbols"]
    assert len(symbols) == len(set(symbols)) == 26 and set(market) <= set(symbols)
    series, sources = {}, {}
    end = int(grid[-1])
    for s in symbols:
        path = m.o.RUNTIME/"full-history"/(s+".sqlite3")
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as db:
            first, = db.execute("SELECT min(t) FROM candles WHERE period='5m' AND t<?", (end,)).fetchone()
        old = desk["first"][s]["5m"]
        assert first == (old if old < end else None), (s, first, old, end)
        series[s] = np.full(len(grid), np.nan)
        offset, digest, overlap = len(grid), None, 0
        if first is not None:
            left = max(first, int(grid[0])-FIVE)
            frame, digest = m.c.bars(s, left+289*FIVE, end)
            offset = len(grid)-len(frame)
            assert offset >= 0 and np.array_equal(grid[offset:], frame.index.as_unit("ms").asi8)
            series[s][offset:] = frame.close.values
        if s in market:
            original = market[s][0]
            seen = np.isfinite(original)
            overlap = int(seen.sum())
            assert overlap > 0 and np.array_equal(series[s][seen], original[seen])
        sources[s] = dict(sha256=digest, offset=offset, observed=len(grid)-offset, overlap=overlap)
    return series, sources


def observation(grid, series, row):
    """The quote index is excluded for the original, matched and each random clock."""
    i = row["i"]
    if i < 289 or i >= len(grid) or row["time"] != grid[i]:
        raise ValueError("Incomplete or misaligned observation clock")
    clip = slice(i-289, i)
    prefix = {s: values[clip] for s, values in series.items()}
    return inspect(grid[clip], prefix, row["time"], row["symbol"], row["side"], row["payer"])


def prepare(folder, name, book, market, grid, records, hashes, desk):
    selected = btc.joint.prepare(folder, name, book, market, grid, records, hashes)
    series, sources = panel(desk, grid, market)
    clocks = {}
    for label, group in m.chain.cc.groups(book["tickets"]):
        proof = clocks[label] = {}
        for t in group:
            k = t["event"]
            if k not in records:
                continue
            assert k not in proof and all(records[k][a] == t[a] for a in ("symbol", "side", "model"))
            row = observation(grid, series, dict(t, payer=records[k]["payer"]))
            assert row["up"]+row["down"]+row["flat"]+len(row["missing"]) == 25
            # The existing replay adapter checks these two endpoints against its own
            # pinned stress tape. They are diagnostics, never a second filter.
            before, at = row["endpoints"][btc.BTC]
            proof[k] = dict(row, i=t["i"], model=t["model"], before=before, at=at)
        batch = list(proof.values())
        for length in (len(batch)//2, len(batch)):
            payload = json.dumps(batch[:length], allow_nan=False).encode()
            flags = json.loads(subprocess.check_output([folder/"check"], input=payload))
            assert flags == [r["drop"] for r in batch[:length]]
    assert clocks["all"].keys() == records.keys()
    assert clocks["matched"].keys() == clocks["random1"].keys() == clocks["random2"].keys()
    assert all(clocks["all"][k] == v for k, v in clocks["matched"].items())
    (folder/f"{name}-btc.gz").write_bytes(m.c.pack(clocks))
    return selected, sources


def check_overlap(periods):
    """Check only shared observations. Original eligibility can differ by window."""
    seen, repeated = {}, Counter()
    for name, group in periods.items():
        for label, data in group.items():
            for k, v in data["proof"].items():
                key = (k, label, v["signal"])
                fields = ("symbol", "side", "endpoints", "digest", "missing", "up", "down", "flat", "opposite")
                signature = tuple(v[x] for x in fields)
                if key in seen:
                    earlier, baseline = seen[key]
                    assert baseline == signature and earlier != name, (key, earlier, name)
                    repeated[label] += 1
                else:
                    seen[key] = name, signature
    assert repeated["all"] > 0
    return dict(repeated)


def split_originals(result, ref):
    """Post-replay only. Attribute on identical pre-filter funded IDs, not survivor IDs."""
    original = m.p.archive(loss.SOURCE, loss.SHA)
    controls = m.p.archive(loss.PAIRS, loss.DIGEST)
    for n, group in result["periods"].items():
        for label, clock in group.items():
            alt = ref["periods"][n][label]
            assert clock["proof"].keys() == alt["proof"].keys()
            for k, row in clock["proof"].items():
                assert all(row[f] == alt["proof"][k][f] for f in (
                    "start", "signal", "quote", "side", "symbol", "model", "payer", "before", "at", "i"))
            for key, account in clock["accounts"].items():
                assert account["base"] == alt["accounts"][key]["base"]
        active = group["all"]
        previous = ref["periods"][n]["all"]["proof"]
        for key, account in active["accounts"].items():
            rows = original["periods"][n]["all"][key]["rows"]
            def bucket(k):
                return ("both" if previous[k]["drop"] else "peers") if active["proof"][k]["drop"] else (
                    "btc" if previous[k]["drop"] else "neither")
            groups = account["comparison"] = {}
            for tag in ("both", "peers", "btc", "neither"):
                part = {k: r for k, r in rows.items() if bucket(k) == tag}
                groups[tag] = dict(loss.summarize(part, controls["periods"][n]["rows"]), ids=sorted(part))
            assert set(groups["both"]["ids"]+groups["peers"]["ids"]) == set(account["influence"]["direct"])
            assert isclose(fsum(g["net"] for g in groups.values())+1000, account["base"]["end"], abs_tol=1e-6)


def main(root):
    target = root/"okx26-mac-v6-breadth.json.gz"
    if target.exists():
        raise FileExistsError(target)
    ref = m.p.archive(REF, SHA)
    desk = peers.archive(peers.REVIEWS, peers.INPUTS["reviews"])
    coverage = m.p.archive(btc.past.warm.past.SOURCE, btc.past.warm.past.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(result[k] == ref[k] == coverage[k] for k in ("risk", "versions", "costs"))
    assert ref["windows"] == coverage["windows"] and tuple(ref["keys"]) == btc.lead.cover.KEYS
    assert ref["swift_version"] == subprocess.check_output(["swiftc", "--version"], text=True)
    sources = dict(ref["sources"])
    for f in map(Path, (__file__, RULE, peers.__file__, btc.__file__, btc.joint.__file__, loss.__file__,
                        m.__file__, m.RULE, m.src.__file__, m.c.__file__, btc.week.__file__,
                        btc.week.prior.__file__, btc.lead.__file__, btc.past.__file__, h.__file__, h.prior.source.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update({k: ref[k] for k in ("keys", "locked", "windows", "stress_bars", "swift_version")})
    result.update(inputs=list(dict.fromkeys([*ref["inputs"], SHA, peers.INPUTS["reviews"]])),
                  sources=sources, selection={}, panel={}, symbols=desk["symbols"])
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        m.swift(folder)
        m.policy.shadow.seat.build(folder)
        subprocess.run(["swiftc", "-O", "-parse-as-library", RULE, "-o", folder/"check"], check=True)
        for n in h.NAMES:
            if n == h.prior.NAME:
                _, (book, market, grid, _, _) = h.prior.source.earlier()
            else:
                raw, _, broad, market, grid = start(n)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][n]["added"])
            assert [grid[288], grid[-1]] == result["windows"][n]
            records = coverage["periods"][n]["records"]
            selection, sources = prepare(folder, n, book, market, grid, records, ref["stress_bars"][n], desk)
            assert selection == ref["selection"][n]
            result["selection"][n], result["panel"][n] = selection, sources
            print("prepared", n, len(records), flush=True)
        subprocess.run([m.src.VBT, "-m", btc.MODULE, "--vectorbt", folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    assert result["runtime"] == ref["runtime"]
    result["repeated"] = check_overlap(result["periods"])
    btc.attribute(result)
    split_originals(result, ref)
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
